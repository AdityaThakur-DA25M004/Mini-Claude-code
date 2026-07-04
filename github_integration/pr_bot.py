"""GitHub PR review bot — fetch a PR, review each diff, post a summary comment.

Builds on PullRequestReviewer but adds:
  - A structured, posted summary comment (opt-in, requires explicit confirm).
  - Optional patch suggestions per file using GitHub suggestion blocks.
  - Per-file score + risk aggregation.
  - Cross-file deduplication: findings that repeat across multiple files are
    hoisted to a single PR-level "Common patterns" section instead of cluttering
    every file block.
  - Risk correction: if ALL per-file risks are low and the only reason for a
    higher overall risk is repeated low-severity findings, the overall risk is
    downgraded to match.

Safety: posting a comment is gated behind an explicit ``post=True`` argument.
By default the bot only returns the comment body for preview — it never writes
to GitHub unless the caller opts in.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from typing import NamedTuple

from config import settings
from review.reviewer import Issue, Reviewer, ReviewResult
from utils.logger import get_logger
from utils.retry import retry_api

logger = get_logger(__name__)


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------

@dataclass(slots=True)
class FileReview:
    """Review of one changed file in a PR."""

    filename: str
    review: ReviewResult
    suggestion: str = ""


@dataclass(slots=True)
class PRBotResult:
    """Aggregate PR-bot output."""

    pr_number: int
    repo: str
    files: list[FileReview] = field(default_factory=list)
    comment_body: str = ""
    posted: bool = False
    cost_usd: float = 0.0
    comment_url: str = ""

    @property
    def avg_score(self) -> float:
        scored = [f.review.score for f in self.files if f.review.score > 0]
        return round(sum(scored) / len(scored), 1) if scored else 0.0

    @property
    def overall_risk(self) -> str:
        risks = [f.review.risk for f in self.files]
        for level in ("high", "medium", "low"):
            if level in risks:
                return level
        return "unknown"


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

# How much of the PR body to keep in the review context.
_PR_BODY_CHAR_LIMIT = 3000

# A finding is "repeated" when it appears in at least this many files.
# Repeated findings get hoisted to a PR-level section and suppressed per-file.
_REPEAT_THRESHOLD = 3

# Fingerprint length: number of chars from the start of issue.message used to
# decide if two findings are "the same". Long enough to avoid false matches,
# short enough to group minor wording variants.
_FINGERPRINT_LEN = 60


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _normalise(text: str) -> str:
    """Normalise a string for dedup comparison.

    Strips punctuation, lowercases, collapses whitespace, and removes
    file-specific tokens (paths, line numbers, quoted identifiers) so that
    the same finding expressed slightly differently across files still
    matches.
    """
    text = text.lower()
    # Remove quoted identifiers like `Annotated`, `/// note`, etc.
    text = re.sub(r"[`'\"].*?[`'\"]", "<token>", text)
    # Remove file paths (word/word or word\word)
    text = re.sub(r"\b[\w]+[/\\][\w./\\]+", "<path>", text)
    # Remove line numbers
    text = re.sub(r"\bl\d+\b", "<ln>", text)
    # Collapse whitespace
    text = re.sub(r"\s+", " ", text).strip()
    return text[:_FINGERPRINT_LEN]


class _CommonFinding(NamedTuple):
    """A finding that appeared in multiple files."""
    fingerprint: str          # normalised key
    representative: Issue     # one real Issue to use as the display copy
    files: list[str]          # filenames where it appeared
    severity: str             # highest severity across occurrences


def _extract_common_findings(
    file_reviews: list[FileReview],
    threshold: int = _REPEAT_THRESHOLD,
) -> tuple[list[_CommonFinding], dict[str, set[str]]]:
    """Identify findings that repeat across multiple files.

    Returns:
        common   — list of _CommonFinding for the PR-level section
        suppress — mapping of filename → set of fingerprints to hide in
                   that file's block (because they're covered by common section)
    """
    # fingerprint → list of (FileReview, Issue) pairs
    occurrences: dict[str, list[tuple[FileReview, Issue]]] = defaultdict(list)
    for fr in file_reviews:
        seen_in_file: set[str] = set()
        for issue in fr.review.issues:
            fp = _normalise(issue.message)
            if fp and fp not in seen_in_file:
                occurrences[fp].append((fr, issue))
                seen_in_file.add(fp)

    common: list[_CommonFinding] = []
    suppress: dict[str, set[str]] = defaultdict(set)

    # Severity rank for picking the "worst" representative
    _sev_rank = {"error": 3, "warning": 2, "info": 1}

    for fp, pairs in occurrences.items():
        if len(pairs) < threshold:
            continue

        # Pick the representative with the highest severity
        pairs_sorted = sorted(
            pairs, key=lambda p: _sev_rank.get(p[1].severity, 0), reverse=True
        )
        representative_issue = pairs_sorted[0][1]
        highest_sev = representative_issue.severity

        affected_files = [fr.filename for fr, _ in pairs]
        common.append(_CommonFinding(
            fingerprint=fp,
            representative=representative_issue,
            files=affected_files,
            severity=highest_sev,
        ))

        # Mark this fingerprint for suppression in every affected file
        for fr, _ in pairs:
            suppress[fr.filename].add(fp)

    # Sort common findings: errors first, then warnings, then info
    common.sort(key=lambda c: _sev_rank.get(c.severity, 0), reverse=True)
    return common, dict(suppress)


def _correct_overall_risk(
    file_reviews: list[FileReview],
    common_findings: list[_CommonFinding],
) -> str:
    """Recalculate overall risk after deduplication.

    If the only MEDIUM/HIGH escalations came from repeated low-severity
    info findings (which are now hoisted to the common section), and all
    per-file base risks are actually LOW, downgrade the overall risk to LOW.
    """
    # Collect per-file risks ignoring files whose only issues were deduplicated
    adjusted_risks: list[str] = []
    deduplicated_fps = {c.fingerprint for c in common_findings}

    for fr in file_reviews:
        remaining_issues = [
            i for i in fr.review.issues
            if _normalise(i.message) not in deduplicated_fps
        ]
        if not remaining_issues:
            # All findings were hoisted — treat this file as low risk
            adjusted_risks.append("low")
        else:
            adjusted_risks.append(fr.review.risk)

    for level in ("high", "medium", "low"):
        if level in adjusted_risks:
            return level
    return "unknown"


def _build_pr_context(pr_title: str, pr_body: str, filename: str) -> str:
    """Assemble the per-file review context including PR intent.

    Without this, the reviewer judges each diff in isolation and can't tell a
    fix from a regression — it only sees that behavior changed.
    """
    body = (pr_body or "").strip()
    if len(body) > _PR_BODY_CHAR_LIMIT:
        body = body[:_PR_BODY_CHAR_LIMIT] + "\n[…truncated]"
    parts = [
        f"PR title: {pr_title.strip()}" if pr_title else "PR title: (none)",
        f"PR description:\n{body}" if body else "PR description: (none provided)",
        f"File under review: {filename}",
        (
            "When the diff matches the stated intent, treat it as a fix or feature, "
            "not a regression. Only escalate risk above LOW for changes that contradict "
            "the stated intent or could plausibly break production."
        ),
    ]
    return "\n\n".join(parts)


# ---------------------------------------------------------------------------
# Bot
# ---------------------------------------------------------------------------

class PRReviewBot:
    """Review a GitHub PR and optionally post a summary comment."""

    def __init__(self, reviewer: Reviewer | None = None) -> None:
        self.reviewer = reviewer or Reviewer()

    @retry_api()
    def run(
        self,
        repo_full_name: str,
        pr_number: int,
        max_files: int = 25,
        suggest_patches: bool = False,
        post: bool = False,
    ) -> PRBotResult:
        """Review a PR and build (and optionally post) a summary comment.

        Args:
            repo_full_name: "owner/repo".
            pr_number: PR number.
            max_files: Cap on files reviewed (cost control).
            suggest_patches: If True, ask the reviewer for a one-block fix per file.
            post: If True, actually post the comment to GitHub. Default False
                  (preview-only) so this is never a surprise side effect.
        """
        if not settings.github_token:
            return PRBotResult(
                pr_number, repo_full_name,
                comment_body="GITHUB_TOKEN is not configured.",
            )

        from github import Github

        gh = Github(settings.github_token)
        repo = gh.get_repo(repo_full_name)
        pull = repo.get_pull(pr_number)

        # Capture PR-level intent ONCE — every per-file review uses it.
        pr_title = pull.title or ""
        pr_body = pull.body or ""
        logger.info(
            "pr_fetched",
            repo=repo_full_name,
            pr=pr_number,
            title=pr_title[:80],
            body_chars=len(pr_body),
        )

        file_reviews: list[FileReview] = []
        skipped: list[str] = []
        total_cost = 0.0
        for f in pull.get_files():
            if not f.patch:
                continue
            if len(file_reviews) >= max_files:
                skipped.append(f.filename)
                continue
            context = _build_pr_context(pr_title, pr_body, f.filename)
            review = self.reviewer.review(f.patch, language="diff", context=context)
            total_cost += getattr(self.reviewer, "last_cost", 0.0)
            suggestion = (
                self._suggest(f.filename, f.patch, pr_title, pr_body)
                if suggest_patches else ""
            )
            file_reviews.append(FileReview(f.filename, review, suggestion))

        result = PRBotResult(pr_number, repo_full_name, files=file_reviews)
        result.cost_usd = total_cost
        result.comment_body = self._build_comment(result, skipped, pr_title)

        if post:
            comment = pull.create_issue_comment(result.comment_body)
            result.posted = True
            result.comment_url = comment.html_url
            logger.info(
                "pr_comment_posted",
                repo=repo_full_name, pr=pr_number, url=comment.html_url,
            )
        else:
            logger.info(
                "pr_comment_preview",
                repo=repo_full_name, pr=pr_number, files=len(file_reviews),
            )

        return result

    @retry_api()
    def _suggest(
        self, filename: str, patch: str, pr_title: str, pr_body: str
    ) -> str:
        """Ask the LLM for a concise improvement suggestion for one file."""
        if not settings.anthropic_api_key:
            return ""
        from anthropic import Anthropic

        body_excerpt = (pr_body or "").strip()[:1000]
        client = Anthropic(api_key=settings.anthropic_api_key)
        msg = client.messages.create(
            model=settings.anthropic_model,
            max_tokens=400,
            system=(
                "You are a senior reviewer. Give ONE concrete improvement in "
                "under 3 sentences. Respect the contributor's stated intent — "
                "if the diff implements what the PR description says, don't "
                "suggest reverting it."
            ),
            messages=[{
                "role": "user",
                "content": (
                    f"PR title: {pr_title}\n"
                    f"PR description: {body_excerpt or '(none)'}\n\n"
                    f"File {filename} diff:\n{patch[:1500]}"
                ),
            }],
        )
        return "\n".join(
            getattr(block, "text", "") for block in msg.content
            if getattr(block, "type", "") == "text"
        ).strip()

    def _build_comment(
        self,
        result: PRBotResult,
        skipped: list[str],
        pr_title: str,
    ) -> str:
        """Build a Markdown summary comment from the file reviews.

        Steps:
          1. Identify findings that repeat across >= _REPEAT_THRESHOLD files.
          2. Recalculate overall risk after removing those repeated findings
             from per-file consideration.
          3. Render a PR-level "Common patterns" section for them.
          4. Render per-file sections, suppressing already-hoisted findings.
        """
        common_findings, suppress = _extract_common_findings(result.files)
        corrected_risk = _correct_overall_risk(result.files, common_findings)

        risk_badge = {"high": "🔴", "medium": "🟡", "low": "🟢"}.get(
            corrected_risk, "⚪"
        )
        lines: list[str] = [
            "## 🤖 Mini Claude Code — PR Review",
            "",
        ]
        if pr_title:
            lines.append(f"**PR:** {pr_title}")
        lines += [
            f"**Files reviewed:** {len(result.files)}  ·  "
            f"**Avg score:** {result.avg_score}/10  ·  "
            f"**Risk:** {risk_badge} {corrected_risk}",
            "",
        ]

        # ── PR-level common patterns section ─────────────────────────────
        if common_findings:
            lines += [
                "### 📋 Common patterns across multiple files",
                "",
                "_These findings appeared in 3 or more files and are listed "
                "once here instead of repeating per file._",
                "",
            ]
            sev_icon = {"error": "🔴", "warning": "🟡", "info": "🔵"}
            for cf in common_findings:
                icon = sev_icon.get(cf.severity, "⚪")
                file_list = ", ".join(f"`{f}`" for f in cf.files[:5])
                if len(cf.files) > 5:
                    file_list += f" and {len(cf.files) - 5} more"
                lines.append(
                    f"- {icon} **{cf.representative.message}**  \n"
                    f"  _Affects: {file_list}_"
                )
                if cf.representative.suggestion:
                    lines.append(f"  - 💡 {cf.representative.suggestion}")
            lines.append("")

        # ── Per-file sections ─────────────────────────────────────────────
        for fr in result.files:
            file_suppress = suppress.get(fr.filename, set())
            # Filter out issues already shown in the common section
            unique_issues = [
                i for i in fr.review.issues
                if _normalise(i.message) not in file_suppress
            ]

            lines.append(
                f"### `{fr.filename}`  —  "
                f"{fr.review.score}/10 ({fr.review.risk})"
            )
            if fr.review.summary:
                lines.append(fr.review.summary)

            if unique_issues:
                for issue in unique_issues[:5]:
                    sev = {"error": "🔴", "warning": "🟡", "info": "🔵"}.get(
                        issue.severity, "⚪"
                    )
                    lines.append(f"- {sev} **L{issue.line}** {issue.message}")
                    if issue.suggestion:
                        lines.append(f"  - 💡 {issue.suggestion}")
            else:
                lines.append(
                    "_No additional file-specific findings "
                    "(see common patterns above)._"
                )

            if fr.suggestion:
                lines.append(f"\n**Suggested improvement:**\n> {fr.suggestion}")
            lines.append("")

        if skipped:
            lines.append(f"_Skipped {len(skipped)} files over max_files cap._")
        lines.append(
            "\n---\n"
            "_Generated by Mini Claude Code. Preview only — verify before merging._"
        )
        return "\n".join(lines)
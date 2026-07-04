"""Review GitHub pull requests: fetch diff → review → summary comment → patches."""

from __future__ import annotations

from dataclasses import dataclass, field

from config import settings
from review.reviewer import Reviewer
from utils.logger import get_logger
from utils.retry import retry_api

logger = get_logger(__name__)


@dataclass(slots=True)
class FileReview:
    """Review of a single changed file in a PR."""

    filename: str
    summary: str
    risk: str
    score: int
    suggested_patch: str = ""


@dataclass(slots=True)
class PRReview:
    """Aggregate review result for a pull request."""

    files_reviewed: int
    body: str
    file_reviews: list[FileReview] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    comment_url: str | None = None

    @property
    def avg_score(self) -> float:
        scores = [f.score for f in self.file_reviews if f.score > 0]
        return round(sum(scores) / len(scores), 1) if scores else 0.0


class PullRequestReviewer:
    """Fetch PR files, review their patches, and assemble a summary comment."""

    def __init__(self, reviewer: Reviewer | None = None) -> None:
        self.reviewer = reviewer or Reviewer()

    @retry_api()
    def review(
        self,
        repo_full_name: str,
        pull_number: int,
        max_files: int = 25,
        suggest_patches: bool = False,
        post_comment: bool = False,
    ) -> PRReview:
        """Review a GitHub pull request.

        Args:
            repo_full_name: "owner/repo".
            pull_number: PR number.
            max_files: Cap on reviewed files (cost control).
            suggest_patches: If True, ask the LLM for a corrected version of each file.
            post_comment: If True, post the summary as a PR comment (requires write token).
        """
        if not settings.github_token:
            return PRReview(0, "GITHUB_TOKEN is not configured.")
        from github import Github

        gh = Github(settings.github_token)
        repo = gh.get_repo(repo_full_name)
        pull = repo.get_pull(pull_number)

        file_reviews: list[FileReview] = []
        skipped: list[str] = []
        count = 0

        for file in pull.get_files():
            if not file.patch:
                continue
            if count >= max_files:
                skipped.append(file.filename)
                continue
            count += 1

            result = self.reviewer.review(
                file.patch, language="diff", context=f"PR diff for {file.filename}"
            )
            patch_text = ""
            if suggest_patches and result.score and result.score < 8:
                patch_text = self._suggest_patch(file.filename, file.patch)

            file_reviews.append(
                FileReview(
                    filename=file.filename,
                    summary=result.summary,
                    risk=result.risk,
                    score=result.score,
                    suggested_patch=patch_text,
                )
            )

        body = self._assemble_comment(repo_full_name, pull_number, file_reviews, skipped)

        comment_url = None
        if post_comment and file_reviews:
            # Posting is a side effect — guarded so it only happens on explicit request.
            try:
                issue = repo.get_issue(pull_number)
                comment = issue.create_comment(body)
                comment_url = comment.html_url
                logger.info("pr_comment_posted", url=comment_url)
            except Exception as exc:
                logger.error("pr_comment_failed", error=str(exc))

        logger.info(
            "pr_reviewed",
            repo=repo_full_name,
            pull=pull_number,
            files=count,
            skipped=len(skipped),
        )
        return PRReview(
            files_reviewed=count,
            body=body,
            file_reviews=file_reviews,
            skipped=skipped,
            comment_url=comment_url,
        )

    def _suggest_patch(self, filename: str, diff: str) -> str:
        """Ask the LLM for a corrected version of a flagged file."""
        if not settings.anthropic_api_key:
            return ""
        from anthropic import Anthropic

        client = Anthropic(api_key=settings.anthropic_api_key)
        msg = client.messages.create(
            model=settings.anthropic_model,
            max_tokens=1200,
            system=(
                "You are a senior engineer suggesting a concrete fix for a PR diff. "
                "Return ONLY a unified diff (```diff fenced) implementing your suggestion."
            ),
            messages=[{"role": "user", "content": f"File: {filename}\n\nDiff:\n{diff}"}],
        )
        return "\n".join(
            getattr(b, "text", "") for b in msg.content if getattr(b, "type", "") == "text"
        ).strip()

    def _assemble_comment(
        self,
        repo: str,
        pull_number: int,
        reviews: list[FileReview],
        skipped: list[str],
    ) -> str:
        """Build the Markdown summary comment for the PR."""
        if not reviews:
            return "No reviewable code changes found in this PR."

        avg = round(
            sum(r.score for r in reviews if r.score > 0)
            / max(1, len([r for r in reviews if r.score > 0])),
            1,
        )
        high_risk = [r for r in reviews if r.risk == "high"]

        lines = [
            f"## 🤖 Automated review — {repo}#{pull_number}",
            "",
            f"**Files reviewed:** {len(reviews)}  ·  "
            f"**Avg score:** {avg}/10  ·  "
            f"**High-risk files:** {len(high_risk)}",
            "",
        ]

        for r in reviews:
            emoji = {"high": "🔴", "medium": "🟡", "low": "🟢"}.get(r.risk, "⚪")
            lines.append(f"### {emoji} `{r.filename}`  ({r.score}/10, {r.risk} risk)")
            lines.append(r.summary)
            if r.suggested_patch:
                lines.append("\n<details><summary>Suggested patch</summary>\n")
                lines.append(r.suggested_patch)
                lines.append("\n</details>")
            lines.append("")

        if skipped:
            lines.append(
                f"_Skipped {len(skipped)} file(s) over the review cap: "
                + ", ".join(f"`{s}`" for s in skipped[:10])
                + ("…" if len(skipped) > 10 else "")
                + "_"
            )

        lines.append("\n---\n_Generated by Mini Claude Code PR bot._")
        return "\n".join(lines)

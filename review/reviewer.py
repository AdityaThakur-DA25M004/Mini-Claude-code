"""Code review helper with structured JSON output, severity scoring, and code metrics."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field

from config import settings
from review.metrics import CodeMetrics, analyse
from utils.cache import LLMCache
from utils.logger import get_logger
from utils.retry import retry_api
from utils.telemetry import span

logger = get_logger(__name__)


@dataclass(slots=True)
class Issue:
    """One review finding with location and severity."""

    line: int          # best-effort line number (0 = whole-file)
    severity: str      # "error" | "warning" | "info"
    message: str
    suggestion: str


@dataclass(slots=True)
class ReviewResult:
    """Structured review output — LLM findings + static metrics."""

    summary: str
    findings: list[str]
    risk: str                                    # "low" | "medium" | "high"
    score: int                                   # 1–10 (10 = excellent)
    issues: list[Issue] = field(default_factory=list)
    metrics: CodeMetrics | None = None

    def to_dict(self) -> dict[str, object]:
        d = asdict(self)
        return d


_SYSTEM = (
    "You are a senior code reviewer. Read the provided context CAREFULLY before "
    "analyzing the diff. The context may include a PR title and description that "
    "states the contributor's intent.\n\n"
    "Reviewing principles:\n"
    "  1. If the diff implements what the PR description states, treat it as the "
    "intended change — not a regression. Do not recommend reverting an intentional change.\n"
    "  2. Flag a behavior change as a bug ONLY if it contradicts the stated intent OR "
    "the description is silent about behavior and the change looks unsafe.\n"
    "  3. Risk calibration:\n"
    "     - LOW:    routine fixes, refactors, doc updates, test updates, changes that "
    "match the stated intent and don't touch production-critical paths.\n"
    "     - MEDIUM: behavior changes the description does not explain, missing tests "
    "for new behavior, public-API changes without docs.\n"
    "     - HIGH:   diff contradicts the stated intent, removes safety checks, "
    "introduces a plausible production breakage, or has security implications.\n"
    "  4. Score calibration (1–10): correct + complete fixes scoring 8–10, minor nits "
    "lowering by 1, missing docs/tests lowering by 1–2. Reserve 5 or lower for diffs "
    "that look broken or contradict the PR description.\n"
    "  5. Do not invent issues to fill space. If a diff is clean, say so and give a "
    "high score with an empty or short issues list.\n\n"
    "Return ONLY a JSON object — no markdown, no prose.\n"
    "Schema: {\"summary\": str, \"risk\": \"low\"|\"medium\"|\"high\", \"score\": 1-10,\n"
    "  \"issues\": [{\"line\": int, \"severity\": \"error\"|\"warning\"|\"info\",\n"
    "               \"message\": str, \"suggestion\": str}]}"
)


class Reviewer:
    """Review code for correctness, maintainability, security, and test coverage."""

    def __init__(self, cache: LLMCache | None = None) -> None:
        self.cache = cache or LLMCache()
        self.last_cost: float = 0.0  # USD cost of the most recent review() call

    @span("reviewer")
    @retry_api()
    def review(
        self,
        code: str,
        language: str = "python",
        context: str = "",
    ) -> ReviewResult:
        """Return a ReviewResult with LLM findings + static code metrics.

        Args:
            code: Source code to review.
            language: Programming language for the prompt.
            context: Background on what the change is for. For PR reviews this
                     should include the PR title and description so the reviewer
                     can judge intent vs. implementation. For ad-hoc reviews,
                     pass a short description of what the code is supposed to do.
        """
        # Always run static metrics — no API call needed
        metrics = analyse(code) if language == "python" else None
        self.last_cost = 0.0  # reset; set after a real API call

        # Put context BEFORE the code so the model reads intent first.
        if context:
            prompt = (
                f"## Context\n\n{context}\n\n"
                f"## {language.capitalize()} code to review\n\n"
                f"```{language}\n{code}\n```"
            )
        else:
            prompt = (
                f"## {language.capitalize()} code to review\n\n"
                f"(No additional context provided — judge on the code alone.)\n\n"
                f"```{language}\n{code}\n```"
            )

        cached = self.cache.get(prompt, _SYSTEM, settings.anthropic_model)
        if cached:
            return self._parse(cached, metrics)

        if not settings.anthropic_api_key:
            findings = ["LLM review skipped — ANTHROPIC_API_KEY not configured."]
            return ReviewResult(
                summary="Static analysis only (no API key).",
                findings=findings,
                risk="unknown",
                score=0,
                metrics=metrics,
            )

        from anthropic import Anthropic

        client = Anthropic(api_key=settings.anthropic_api_key)
        msg = client.messages.create(
            model=settings.anthropic_model,
            max_tokens=1500,
            system=_SYSTEM,
            messages=[{"role": "user", "content": prompt}],
        )
        text = "\n".join(
            getattr(block, "text", "") for block in msg.content if getattr(block, "type", "") == "text"
        )
        from utils.cost import cost_from_response
        self.last_cost = cost_from_response(settings.anthropic_model, msg)
        self.cache.set(prompt, _SYSTEM, settings.anthropic_model, text)
        result = self._parse(text, metrics)
        logger.info(
            "review_done",
            score=result.score,
            risk=result.risk,
            issues=len(result.issues),
            mi=metrics.maintainability_index if metrics else None,
        )
        return result

    def _parse(self, text: str, metrics: CodeMetrics | None) -> ReviewResult:
        """Parse LLM JSON response into a ReviewResult."""
        try:
            raw_text = text.strip()
            # Strip accidental markdown fences
            if raw_text.startswith("```"):
                lines = raw_text.splitlines()
                raw_text = "\n".join(lines[1:-1] if lines[-1].strip() == "```" else lines[1:])
            data = json.loads(raw_text)
        except (json.JSONDecodeError, ValueError):
            # Graceful fallback: treat the raw text as the summary
            return ReviewResult(
                summary=text.strip()[:500],
                findings=[text.strip()],
                risk="unknown",
                score=5,
                metrics=metrics,
            )

        issues = [
            Issue(
                line=int(i.get("line", 0)),
                severity=i.get("severity", "info"),
                message=i.get("message", ""),
                suggestion=i.get("suggestion", ""),
            )
            for i in data.get("issues", [])
        ]
        findings = [f"{i.severity.upper()} line {i.line}: {i.message}" for i in issues]
        return ReviewResult(
            summary=data.get("summary", ""),
            findings=findings,
            risk=data.get("risk", "unknown"),
            score=int(data.get("score", 5)),
            issues=issues,
            metrics=metrics,
        )
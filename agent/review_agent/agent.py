"""ReviewAgent: deterministic-first evaluation of generated edits.

Orchestrates edit capture → deterministic checks → completion verification →
(optional) LLM escalation → a structured :class:`ReviewReport` with a decision.
The LLM is consulted only when the deterministic checks find nothing serious yet
there is substantive code to judge for correctness/edge-cases *and* the
``enable_review_agent_llm`` sub-flag is set — keeping the agent fast, offline, and
testable by default.
"""

from __future__ import annotations

from time import perf_counter

from agent.repository.advisor_util import normalize_path
from agent.review_agent import checks, context, verification
from agent.review_agent.edits import extract_edits
from agent.review_agent.models import (
    EditRecord,
    Finding,
    ReviewDecision,
    ReviewReport,
    Severity,
)
from config import settings
from utils.logger import get_logger

logger = get_logger(__name__)

# Confidence penalties per finding severity (applied by the loop node).
_PENALTY = {Severity.Major.value: -0.15, Severity.Minor.value: -0.02}
_MIN_DELTA = -0.5


class ReviewAgent:
    """Evaluate generated edits before the loop completes."""

    def review(self, state: dict) -> ReviewReport:
        """Produce a structured review of the turn's generated edits."""
        t0 = perf_counter()
        edits = extract_edits(state.get("messages", []) or [])
        report = ReviewReport(reviewed_edits=edits)
        if not edits:
            report.duration_ms = round((perf_counter() - t0) * 1000, 3)
            return report  # nothing generated → nothing to gate

        ctx = context.build()

        findings: list[Finding] = []
        for edit in edits:
            findings += checks.run_all(edit, ctx)
        vfindings, vsummary = verification.verify(state, edits, ctx)
        findings += vfindings
        report.verification = vsummary

        if self._should_escalate(findings, edits) and getattr(
            settings, "enable_review_agent_llm", False
        ):
            llm = self._llm_review(edits)
            findings += llm
            report.used_llm = True

        report.findings = findings
        report.decision = self._decide(findings).value
        report.confidence_delta = self._confidence_delta(findings)
        report.duration_ms = round((perf_counter() - t0) * 1000, 3)
        logger.info(
            "review_agent",
            edits=len(edits),
            findings=len(findings),
            decision=report.decision,
            used_llm=report.used_llm,
        )
        return report

    # ── decision logic ────────────────────────────────────────────────────────

    @staticmethod
    def _decide(findings: list[Finding]) -> ReviewDecision:
        if any(f.severity == Severity.Critical.value for f in findings):
            return ReviewDecision.ReturnToEditing
        if any(f.severity == Severity.Major.value for f in findings):
            return ReviewDecision.Iterate
        return ReviewDecision.Accept

    @staticmethod
    def _confidence_delta(findings: list[Finding]) -> float:
        delta = sum(_PENALTY.get(f.severity, 0.0) for f in findings)
        return round(max(_MIN_DELTA, delta), 4)

    @staticmethod
    def _should_escalate(findings: list[Finding], edits: list[EditRecord]) -> bool:
        """Escalate only when deterministic checks were inconclusive.

        i.e. no critical/major finding, but there is substantive non-test code
        whose correctness / edge cases a human-style reviewer could still judge.
        """
        if any(f.severity in (Severity.Critical.value, Severity.Major.value) for f in findings):
            return False
        return any(
            not e.is_test and e.content.strip() and "def " in e.content
            for e in edits
        )

    # ── LLM escalation (optional, off by default) ─────────────────────────────

    def _llm_review(self, edits: list[EditRecord]) -> list[Finding]:
        """Map the existing LLM Reviewer's output into review findings."""
        out: list[Finding] = []
        try:
            from review.reviewer import Reviewer

            reviewer = Reviewer()
            for edit in edits:
                if edit.is_test or not edit.content.strip():
                    continue
                result = reviewer.review(
                    edit.content,
                    language="python",
                    context=f"Edited file {normalize_path(edit.file_path)}; judge correctness and edge cases.",
                )
                for issue in result.issues:
                    out.append(
                        Finding(
                            severity=self._map_issue_severity(issue.severity),
                            category="llm",
                            explanation=f"{issue.message} (line {issue.line}).",
                            confidence=0.5,
                            affected_files=[edit.file_path],
                            suggested_fix=issue.suggestion,
                            metadata={"source": "llm_reviewer", "risk": result.risk},
                        )
                    )
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning("review_agent_llm_failed", error=str(exc))
        return out

    @staticmethod
    def _map_issue_severity(sev: str) -> str:
        return {
            "error": Severity.Major.value,
            "warning": Severity.Minor.value,
            "info": Severity.Informational.value,
        }.get(sev, Severity.Informational.value)

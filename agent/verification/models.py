"""Data shapes for the staged Verification Pipeline.

The pipeline replaces the previous single-pass completion check with an explicit
sequence of stages, each of which produces a **status**, a **confidence**, and a
list of **findings**. The findings reuse :class:`agent.review_agent.models.Finding`
so nothing downstream (telemetry, ``nodes._review_guidance``, the router) needs to
learn a new shape.

Dataclasses with ``to_dict`` so a report serializes cleanly into
:class:`agent.state.AgentState` and Historian telemetry.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass, field
from typing import Any

from agent.review_agent.models import (
    EditRecord,
    Finding,
    ReviewDecision,
    Severity,
)

# Per-severity weight used to turn findings into a 0..1 stage confidence, and the
# confidence penalty applied to the loop's overall confidence (mirrors the
# Review Agent's penalties so the two paths behave consistently).
_CONF_WEIGHT = {
    Severity.Critical.value: 1.0,
    Severity.Major.value: 0.5,
    Severity.Minor.value: 0.2,
    Severity.Informational.value: 0.05,
}
_PENALTY = {Severity.Major.value: -0.15, Severity.Minor.value: -0.02}
_MIN_DELTA = -0.5


def _clamp(v: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, v))


class StageStatus(str, enum.Enum):
    """Outcome of one verification stage."""

    Passed  = "passed"    # no findings (or informational only)
    Warning = "warning"   # major/minor findings — attention advised
    Failed  = "failed"    # a critical finding — the stage did not pass
    Skipped = "skipped"   # the stage could not run (e.g. no repository snapshot)


def status_from_findings(findings: list[Finding], *, ran: bool = True) -> StageStatus:
    """Derive a stage status from its findings.

    A **critical** finding fails the stage; any other finding is a warning;
    an empty (or informational-only) result passes. ``ran=False`` marks the stage
    skipped regardless of findings.
    """
    if not ran:
        return StageStatus.Skipped
    if any(f.severity == Severity.Critical.value for f in findings):
        return StageStatus.Failed
    if any(f.severity in (Severity.Major.value, Severity.Minor.value) for f in findings):
        return StageStatus.Warning
    return StageStatus.Passed


def confidence_from_findings(findings: list[Finding]) -> float:
    """0..1 confidence for a stage: 1.0 clean, lower as findings pile up."""
    if not findings:
        return 1.0
    penalty = max(
        f.confidence * _CONF_WEIGHT.get(f.severity, 0.05) for f in findings
    )
    return round(_clamp(1.0 - penalty), 4)


@dataclass(slots=True)
class StageResult:
    """The output of one pipeline stage: status + confidence + findings."""

    name:        str
    status:      str = StageStatus.Passed.value
    confidence:  float = 1.0
    findings:    list[Finding] = field(default_factory=list)
    summary:     dict[str, Any] = field(default_factory=dict)
    duration_ms: float = 0.0

    @classmethod
    def build(
        cls,
        name: str,
        findings: list[Finding],
        *,
        ran: bool = True,
        summary: dict[str, Any] | None = None,
        duration_ms: float = 0.0,
    ) -> StageResult:
        status = status_from_findings(findings, ran=ran)
        conf = 1.0 if status is StageStatus.Skipped else confidence_from_findings(findings)
        return cls(
            name=name,
            status=status.value,
            confidence=conf,
            findings=list(findings),
            summary=dict(summary or {}),
            duration_ms=duration_ms,
        )

    @classmethod
    def skipped(cls, name: str, reason: str) -> StageResult:
        return cls(name=name, status=StageStatus.Skipped.value, confidence=1.0,
                   summary={"skipped_reason": reason})

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "status": self.status,
            "confidence": self.confidence,
            "findings": [f.to_dict() for f in self.findings],
            "summary": self.summary,
            "duration_ms": self.duration_ms,
        }


@dataclass(slots=True)
class PipelineReport:
    """Aggregate result of a full verification pass.

    Deliberately exposes the same public surface as
    :class:`agent.review_agent.models.ReviewReport` (``findings`` / ``decision`` /
    ``confidence_delta`` / ``reviewed_edits`` / ``verification`` / ``counts`` /
    ``to_dict``) so the review graph node and router consume it unchanged — plus
    the staged detail (``stages`` / ``overall_status`` / ``overall_confidence``).
    """

    stages:            list[StageResult] = field(default_factory=list)
    findings:          list[Finding] = field(default_factory=list)
    decision:          str = ReviewDecision.Accept.value
    overall_status:    str = StageStatus.Passed.value
    overall_confidence: float = 1.0
    confidence_delta:  float = 0.0
    verification:      dict[str, Any] = field(default_factory=dict)
    reviewed_edits:    list[EditRecord] = field(default_factory=list)
    used_llm:          bool = False
    duration_ms:       float = 0.0

    # ── aggregation helpers ────────────────────────────────────────────────────

    def counts(self) -> dict[str, int]:
        out = {s.value: 0 for s in Severity}
        for f in self.findings:
            out[f.severity] = out.get(f.severity, 0) + 1
        return out

    def stage_statuses(self) -> dict[str, str]:
        return {s.name: s.status for s in self.stages}

    def failed_stages(self) -> list[str]:
        return [s.name for s in self.stages if s.status == StageStatus.Failed.value]

    @staticmethod
    def decide(findings: list[Finding]) -> ReviewDecision:
        if any(f.severity == Severity.Critical.value for f in findings):
            return ReviewDecision.ReturnToEditing
        if any(f.severity == Severity.Major.value for f in findings):
            return ReviewDecision.Iterate
        return ReviewDecision.Accept

    @staticmethod
    def confidence_penalty(findings: list[Finding]) -> float:
        delta = sum(_PENALTY.get(f.severity, 0.0) for f in findings)
        return round(max(_MIN_DELTA, delta), 4)

    def finalize(self) -> PipelineReport:
        """Roll the stage results up into the aggregate fields."""
        self.findings = [f for st in self.stages for f in st.findings]
        self.decision = self.decide(self.findings).value
        self.confidence_delta = self.confidence_penalty(self.findings)
        self.overall_status = self._overall_status().value
        self.overall_confidence = self._overall_confidence()
        return self

    def _overall_status(self) -> StageStatus:
        graded = [s for s in self.stages if s.status != StageStatus.Skipped.value]
        if any(s.status == StageStatus.Failed.value for s in graded):
            return StageStatus.Failed
        if any(s.status == StageStatus.Warning.value for s in graded):
            return StageStatus.Warning
        return StageStatus.Passed

    def _overall_confidence(self) -> float:
        confs = [s.confidence for s in self.stages if s.status != StageStatus.Skipped.value]
        if not confs:
            return 1.0
        if self.overall_status == StageStatus.Failed.value:
            return round(min(confs), 4)
        return round(sum(confs) / len(confs), 4)

    def to_dict(self) -> dict[str, Any]:
        return {
            "decision": self.decision,
            "overall_status": self.overall_status,
            "overall_confidence": self.overall_confidence,
            "confidence_delta": self.confidence_delta,
            "stages": [s.to_dict() for s in self.stages],
            "stage_statuses": self.stage_statuses(),
            "findings": [f.to_dict() for f in self.findings],
            "counts": self.counts(),
            "verification": self.verification,
            "reviewed_edits": [e.to_dict() for e in self.reviewed_edits],
            "used_llm": self.used_llm,
            "duration_ms": self.duration_ms,
        }

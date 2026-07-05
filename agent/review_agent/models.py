"""Data shapes for the Review Agent.

The Review Agent evaluates *generated edits* before the loop completes. It is not
a planner: it produces structured **findings** and a **decision** the planner/loop
consumes. Dataclasses (mirroring :mod:`review.reviewer`) with ``to_dict`` so the
findings serialize cleanly into :class:`agent.state.AgentState` and Historian
telemetry.
"""

from __future__ import annotations

import enum
from dataclasses import asdict, dataclass, field
from typing import Any


class Severity(str, enum.Enum):
    """Finding severity, ordered most→least serious."""

    Critical      = "critical"
    Major         = "major"
    Minor         = "minor"
    Informational = "informational"

    @property
    def rank(self) -> int:
        return {"critical": 3, "major": 2, "minor": 1, "informational": 0}[self.value]


class ReviewDecision(str, enum.Enum):
    """What the loop should do with a review report."""

    ReturnToEditing = "return_to_editing"  # a critical finding — go fix it
    Iterate         = "iterate"            # a major finding — reduce confidence, allow another pass
    Accept          = "accept"             # only minor/informational (or nothing) — record and finish


@dataclass(slots=True)
class Finding:
    """One structured review finding."""

    severity:       str                      # a Severity value
    category:       str                      # correctness | regression | tests | ...
    explanation:    str
    confidence:     float = 1.0              # 0..1 — how sure the check is
    affected_files: list[str] = field(default_factory=list)
    suggested_fix:  str = ""
    metadata:       dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class EditRecord:
    """A single generated edit captured from the loop's tool history."""

    file_path:    str
    content:      str
    tool:         str = ""                   # edit_file | write_and_test
    is_test:      bool = False
    tests_passed: bool | None = None         # from write_and_test result, if any
    rolled_back:  bool = False

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["chars"] = len(self.content)
        d.pop("content", None)               # keep telemetry small
        return d


@dataclass(slots=True)
class ReviewReport:
    """Structured output of one Review Agent pass."""

    findings:         list[Finding] = field(default_factory=list)
    decision:         str = ReviewDecision.Accept.value
    verification:     dict[str, Any] = field(default_factory=dict)
    confidence_delta: float = 0.0
    duration_ms:      float = 0.0
    reviewed_edits:   list[EditRecord] = field(default_factory=list)
    used_llm:         bool = False

    def counts(self) -> dict[str, int]:
        """Findings tallied by severity value."""
        out = {s.value: 0 for s in Severity}
        for f in self.findings:
            out[f.severity] = out.get(f.severity, 0) + 1
        return out

    def has(self, severity: Severity) -> bool:
        return any(f.severity == severity.value for f in self.findings)

    def to_dict(self) -> dict[str, Any]:
        return {
            "findings": [f.to_dict() for f in self.findings],
            "decision": self.decision,
            "verification": self.verification,
            "confidence_delta": self.confidence_delta,
            "duration_ms": self.duration_ms,
            "counts": self.counts(),
            "reviewed_edits": [e.to_dict() for e in self.reviewed_edits],
            "used_llm": self.used_llm,
        }

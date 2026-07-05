"""Staged Verification Pipeline.

Replaces the Review Agent's single-pass completion check with an explicit,
inspectable sequence of stages — Static Analysis, Repository Consistency,
Dependency Validation, Targeted Test Discovery, Test Execution, Regression
Prediction, and the Review Agent itself — each producing a *status*, a
*confidence*, and structured *findings*. The planner consumes the report before
final completion, and a failing pipeline triggers replanning.

Reuses existing infrastructure (the Review Agent's ``checks``/``verification``,
the repository graphs, and ``ImpactAnalyzer``); flag-gated by
``ENABLE_VERIFICATION_PIPELINE`` and fully backward compatible.
"""

from __future__ import annotations

from agent.verification.models import (
    PipelineReport,
    StageResult,
    StageStatus,
)
from agent.verification.pipeline import VerificationPipeline

__all__ = [
    "VerificationPipeline",
    "PipelineReport",
    "StageResult",
    "StageStatus",
]

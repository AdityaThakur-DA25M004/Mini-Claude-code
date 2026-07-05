"""The staged Verification Pipeline.

Runs the seven stages in order, threading a shared verification summary through
them (so stage 7's completion-confidence check sees what the earlier stages
learned), and rolls the per-stage results up into a single
:class:`~agent.verification.models.PipelineReport`.

The report exposes the same public surface as
:class:`agent.review_agent.models.ReviewReport`, so the existing ``review`` graph
node and router consume it without change — the pipeline simply *replaces* the
old single-pass verification with an explicit, inspectable sequence of stages,
each carrying its own status / confidence / findings.

Deterministic and offline by default: the only optional LLM call is inside stage
7 and is doubly gated (``enable_review_agent_llm`` + inconclusive deterministic
stages). Degrades gracefully when no repository snapshot exists (repo-dependent
stages are marked *skipped*, not failed).
"""

from __future__ import annotations

from collections.abc import Callable
from time import perf_counter
from typing import TYPE_CHECKING, Any

from agent.review_agent import context
from agent.review_agent.edits import extract_edits
from agent.verification import stages as stage_mod
from agent.verification.models import PipelineReport, StageResult
from utils.logger import get_logger

if TYPE_CHECKING:
    from agent.review_agent.context import RepoContext
    from agent.review_agent.models import EditRecord

logger = get_logger(__name__)

_StageFn = Callable[["list[EditRecord]", "RepoContext | None", dict], StageResult]


class VerificationPipeline:
    """Seven-stage verification of a turn's generated edits before completion."""

    def run(self, state: dict) -> PipelineReport:
        t0 = perf_counter()
        edits = extract_edits(state.get("messages", []) or [])
        report = PipelineReport(reviewed_edits=edits)
        if not edits:
            report.duration_ms = round((perf_counter() - t0) * 1000, 3)
            return report  # nothing generated → nothing to verify

        ctx = context.build()
        summary: dict[str, Any] = {}
        accumulated: list = []

        # Stages 1-6: independent, deterministic; each writes into the shared
        # summary so downstream stages (and telemetry) see the full picture.
        for fn in (
            stage_mod.static_analysis,
            stage_mod.repository_consistency,
            stage_mod.dependency_validation,
            stage_mod.test_discovery,
            stage_mod.test_execution,
            stage_mod.regression_prediction,
        ):
            result = self._safe_stage(fn, edits, ctx, state)
            report.stages.append(result)
            summary.update(result.summary)
            accumulated.extend(result.findings)

        # Stage 7: the Review Agent's holistic judgment, given everything above.
        review = self._safe_review_stage(edits, ctx, state, accumulated, summary)
        report.stages.append(review)
        summary.update(review.summary)
        report.used_llm = bool(review.summary.get("used_llm", False))
        report.verification = summary

        report.finalize()
        report.duration_ms = round((perf_counter() - t0) * 1000, 3)
        logger.info(
            "verification_pipeline",
            edits=len(edits),
            overall_status=report.overall_status,
            decision=report.decision,
            findings=len(report.findings),
        )
        return report

    # ── defensive stage runners ────────────────────────────────────────────────

    @staticmethod
    def _safe_stage(fn: _StageFn, edits, ctx, state) -> StageResult:
        try:
            return fn(edits, ctx, state)
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning("verification_stage_failed", stage=fn.__name__, error=str(exc))
            return StageResult.skipped(fn.__name__, f"stage error: {exc}")

    @staticmethod
    def _safe_review_stage(edits, ctx, state, accumulated, summary) -> StageResult:
        try:
            return stage_mod.review_agent_stage(edits, ctx, state, accumulated, summary)
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning("verification_stage_failed", stage="review_agent", error=str(exc))
            return StageResult.skipped("review_agent", f"stage error: {exc}")

"""LangGraph node + router for the Review Agent.

Inserted on the completion edge (``model`` answers without a tool call): before
the loop finalizes, the Review Agent evaluates the turn's generated edits and
decides whether to return control to editing.

* **Critical** finding → route back to ``model`` to fix it (return to editing).
* **Major** finding   → reduce confidence and allow another iteration.
* **Minor/Informational** (or nothing) → record only and finalize.

Bounded by ``max_review_rounds`` so review-driven re-edits can never loop
forever. A no-op — routing straight to ``finalize`` — when the flag is off or no
edits were generated, so the default graph path is unchanged.
"""

from __future__ import annotations

from typing import Any

from agent.review_agent.models import ReviewDecision
from config import settings
from utils.logger import get_logger
from utils.telemetry import span

logger = get_logger(__name__)


def _clamp(v: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, v))


def _gate_enabled() -> bool:
    """The completion gate is active if either the Review Agent or the staged
    Verification Pipeline is enabled."""
    return bool(
        getattr(settings, "enable_review_agent", False)
        or getattr(settings, "enable_verification_pipeline", False)
    )


@span("review")
def review_node(state: dict[str, Any]) -> dict[str, Any]:
    """Review generated edits before completion. No-op unless enabled.

    When ``enable_verification_pipeline`` is set, completion is gated by the
    staged Verification Pipeline (which runs the Review Agent as its final
    stage); otherwise it is gated by the Review Agent alone. Both produce the
    same review decision/findings, so the router below is unchanged.
    """
    if not _gate_enabled():
        return {}
    use_pipeline = getattr(settings, "enable_verification_pipeline", False)
    report: Any
    try:
        if use_pipeline:
            from agent.verification.pipeline import VerificationPipeline

            report = VerificationPipeline().run(state)
        else:
            from agent.review_agent.agent import ReviewAgent

            report = ReviewAgent().review(state)
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning("review_agent_failed", error=str(exc))
        return {}

    if not report.reviewed_edits:
        return {}  # nothing was edited this turn — nothing to gate

    updates: dict[str, Any] = {
        "review_report": report.to_dict(),
        "review_findings": [f.to_dict() for f in report.findings],
        "review_decision": report.decision,
        "review_rounds": int(state.get("review_rounds", 0) or 0) + 1,
    }

    # Major findings reduce confidence (Goal: allow another iteration on a
    # weaker footing). Only touches confidence when the reasoning loop tracks it.
    if report.confidence_delta and state.get("confidence"):
        conf = dict(state.get("confidence", {}) or {})
        conf["overall"] = round(_clamp(float(conf.get("overall", 0.0)) + report.confidence_delta), 4)
        updates["confidence"] = conf

    if use_pipeline:
        updates["verification_report"] = report.to_dict()
        updates["verification_stages"] = [s.to_dict() for s in report.stages]
        # Planner consumes the result before completion; a failing pipeline
        # bumps attempts / adds a remediation task so the loop replans.
        if state.get("task_graph"):
            try:
                from agent.reasoning import planner

                updates["task_graph"] = planner.record_verification(
                    state["task_graph"], report.to_dict()
                )
            except Exception as exc:  # pragma: no cover - defensive
                logger.warning("verification_replan_failed", error=str(exc))
        _publish_pipeline(state, report, updates["review_rounds"])
    else:
        _publish(state, report, updates["review_rounds"])

    logger.info(
        "node_review",
        decision=report.decision,
        findings=len(report.findings),
        round=updates["review_rounds"],
        pipeline=use_pipeline,
    )
    return updates


def review_router(state: dict[str, Any]) -> str:
    """Route after review: ``reedit`` back to the model, or ``finalize``."""
    if not _gate_enabled():
        return "finalize"
    rounds = int(state.get("review_rounds", 0) or 0)
    max_rounds = int(getattr(settings, "max_review_rounds", 2))
    decision = state.get("review_decision")
    if rounds > max_rounds:
        logger.info("review_rounds_exhausted", rounds=rounds)
        return "finalize"
    if decision in (ReviewDecision.ReturnToEditing.value, ReviewDecision.Iterate.value):
        return "reedit"
    return "finalize"


def _publish(state: dict[str, Any], report: Any, review_round: int) -> None:
    """Emit one Historian ReviewAgentCompleted event. Never raises."""
    try:
        from agent.historian.bus import get_event_bus
        from agent.historian.events import Event, EventType

        get_event_bus().publish(
            Event(
                session_id=str(state.get("session_id", "")),
                tool_name="review_agent",
                event_type=EventType.ReviewAgentCompleted,
                metadata={
                    "decision": report.decision,
                    "counts": report.counts(),
                    "confidence_delta": report.confidence_delta,
                    "duration_ms": report.duration_ms,
                    "verification": report.verification,
                    "used_llm": report.used_llm,
                    "review_round": review_round,
                },
            )
        )
    except Exception:  # pragma: no cover - defensive
        pass


def _publish_pipeline(state: dict[str, Any], report: Any, review_round: int) -> None:
    """Emit one Historian VerificationPipelineCompleted event. Never raises."""
    try:
        from agent.historian.bus import get_event_bus
        from agent.historian.events import Event, EventType

        get_event_bus().publish(
            Event(
                session_id=str(state.get("session_id", "")),
                tool_name="verification_pipeline",
                event_type=EventType.VerificationPipelineCompleted,
                metadata={
                    "decision": report.decision,
                    "overall_status": report.overall_status,
                    "overall_confidence": report.overall_confidence,
                    "stage_statuses": report.stage_statuses(),
                    "counts": report.counts(),
                    "confidence_delta": report.confidence_delta,
                    "duration_ms": report.duration_ms,
                    "used_llm": report.used_llm,
                    "review_round": review_round,
                },
            )
        )
    except Exception:  # pragma: no cover - defensive
        pass

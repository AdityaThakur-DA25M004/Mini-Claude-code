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


@span("review")
def review_node(state: dict[str, Any]) -> dict[str, Any]:
    """Review generated edits before completion. No-op unless enabled."""
    if not getattr(settings, "enable_review_agent", False):
        return {}
    try:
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

    _publish(state, report, updates["review_rounds"])
    logger.info(
        "node_review",
        decision=report.decision,
        findings=len(report.findings),
        round=updates["review_rounds"],
    )
    return updates


def review_router(state: dict[str, Any]) -> str:
    """Route after review: ``reedit`` back to the model, or ``finalize``."""
    if not getattr(settings, "enable_review_agent", False):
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

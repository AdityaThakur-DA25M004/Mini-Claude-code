"""Reasoning-loop telemetry — integrates with the Historian (Goal 10).

Rather than introduce a new logging system, each iteration publishes a single
``IterationCompleted`` event on the existing global :class:`EventBus`. The
process-wide :class:`Historian` (when subscribed) records it on the same
timeline as every other coding activity, so the reasoning trace is queryable via
``Historian.timeline``/``get_events`` alongside file writes and test runs.

Everything here is defensive: telemetry must never crash the graph, so a missing
bus, an unsubscribed Historian, or a serialization hiccup is swallowed.
"""

from __future__ import annotations

from typing import Any

from utils.logger import get_logger

logger = get_logger(__name__)

_MAX_TRACE = 50  # keep the in-state trace bounded


def build_snapshot(
    iteration: int,
    *,
    observation: dict[str, Any],
    plan: dict[str, Any],
    confidence: dict[str, Any],
    evidence: dict[str, Any],
    tool_effectiveness: dict[str, Any],
    reflection: dict[str, Any] | None = None,
    stop_rationale: str = "",
) -> dict[str, Any]:
    """Assemble the compact per-iteration reasoning snapshot recorded to state."""
    return {
        "iteration": iteration,
        "observation_summary": observation.get("summary", ""),
        "learned": observation.get("learned", []),
        "plan_status": plan.get("status", ""),
        "open_tasks": sum(
            1 for t in plan.get("tasks", []) if t.get("status") not in ("Completed", "Failed", "Skipped")
        ),
        "confidence": round(float(confidence.get("overall", 0.0)), 3),
        "confidence_delta": round(float(observation.get("confidence_delta", 0.0)), 3),
        "evidence_collected": len(evidence.get("collected", [])),
        "evidence_missing": len(evidence.get("missing", [])),
        "tool_usefulness": {
            name: round(float(stats.get("avg_usefulness", 0.0)), 3)
            for name, stats in tool_effectiveness.items()
        },
        "reflection": (reflection or {}).get("notes", ""),
        "stop_rationale": stop_rationale,
    }


def append_trace(trace: list[dict[str, Any]], snapshot: dict[str, Any]) -> list[dict[str, Any]]:
    """Append a snapshot to the bounded reasoning trace."""
    return [*trace, snapshot][-_MAX_TRACE:]


def publish_iteration(session_id: str, snapshot: dict[str, Any]) -> None:
    """Publish the snapshot as a Historian ``IterationCompleted`` event.

    Never raises. When no Historian is subscribed the event is simply delivered
    to zero subscribers, which is a harmless no-op.
    """
    try:
        from agent.historian.bus import get_event_bus
        from agent.historian.events import Event, EventType

        get_event_bus().publish(
            Event(
                session_id=session_id or "",
                tool_name="reasoning_loop",
                event_type=EventType.IterationCompleted,
                metadata=snapshot,
            )
        )
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning("reasoning_telemetry_failed", error=str(exc))

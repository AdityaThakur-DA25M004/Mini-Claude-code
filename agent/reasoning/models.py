"""Shared data shapes and factories for the reasoning loop.

Following the idiom already used by :mod:`agent.loop` (plain ``dict``/``list``
structures manipulated by pure functions), the reasoning subsystem stores its
state as JSON-friendly dictionaries rather than objects. This keeps
:class:`agent.state.AgentState` serialization-friendly (checkpointing, streaming)
and every component trivially unit-testable.

Task status strings are reused from :mod:`agent.planning.models` so the loop's
lightweight planner speaks the same vocabulary as the heavyweight Planner Stack.
"""

from __future__ import annotations

from typing import Any

try:  # Reuse the canonical status vocabulary when planning package is importable.
    from agent.planning.models import TaskStatus as _TaskStatus

    PENDING = _TaskStatus.Pending.value
    RUNNING = _TaskStatus.Running.value
    COMPLETED = _TaskStatus.Completed.value
    FAILED = _TaskStatus.Failed.value
    SKIPPED = _TaskStatus.Skipped.value
except Exception:  # pragma: no cover - pydantic-free fallback
    PENDING, RUNNING, COMPLETED, FAILED, SKIPPED = (
        "Pending",
        "Running",
        "Completed",
        "Failed",
        "Skipped",
    )

TERMINAL_STATUSES = frozenset({COMPLETED, FAILED, SKIPPED})


def new_task(objective: str, *, kind: str = "explore", depends_on: list[str] | None = None) -> dict[str, Any]:
    """Create a task node for the planner's task graph (Goal 2)."""
    import uuid

    return {
        "id": "t_" + uuid.uuid4().hex[:8],
        "objective": objective.strip(),
        "kind": kind,  # explore | locate | read | edit | test | review | verify
        "status": PENDING,
        "confidence": 0.0,
        "depends_on": list(depends_on or []),
        "evidence_ids": [],
        "attempts": 0,
    }


def empty_confidence() -> dict[str, Any]:
    """Initial confidence record (Goal 3)."""
    return {"overall": 0.0, "per_task": {}, "trend": [], "updated_at": 0.0}


def empty_evidence() -> dict[str, Any]:
    """Initial collected/missing-evidence record (Goal 3)."""
    return {"collected": [], "missing": []}


def empty_evidence_graph() -> dict[str, Any]:
    """Initial execution evidence graph (Goal 6).

    ``nodes`` maps a node id (e.g. ``file:calc.py`` / ``symbol:login``) to a
    record; ``edges`` are ``(src, relation, dst)`` triples; ``explored`` tracks
    ids that have yielded information already.
    """
    return {"nodes": {}, "edges": [], "explored": []}


def clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    """Clamp a float into ``[low, high]``."""
    return max(low, min(high, value))

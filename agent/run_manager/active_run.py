"""Ambient 'active run' scope so graph nodes can report real phase activity.

The 2-node LangGraph (``agent/graph.py``) runs *statelessly* inside
``RunManager.execute`` — the nodes have no ``run_id`` and no reference to the
manager. Without a bridge, the Run Manager can only bracket the whole call, so
its rich state machine (Planning/Editing/Testing/Verifying) never reflects what
the agent actually did.

This module is that bridge. A strategy calls :func:`set_active_run` before
running the engine; ``agent/nodes.call_tools`` then calls
:func:`report_tool_activity` for each dispatched tool, driving Editing/Testing
transitions at *real* boundaries and recording the final test outcome so the run
can be finalised honestly (Verifying → Completed vs Failed).

Everything here is defensive: a lifecycle hiccup must never crash the graph, and
when no run is active (the common flag-off path) every call is a cheap no-op.
"""

from __future__ import annotations

import contextvars
import json
from dataclasses import dataclass
from typing import TYPE_CHECKING

from agent.run_manager.models import RunState

if TYPE_CHECKING:  # avoid a runtime import cycle with manager.py
    from agent.run_manager.manager import RunManager

# Tools that mutate source, and tools that run the test suite.
_EDIT_TOOLS = frozenset({"write_and_test", "edit_file"})
_TEST_TOOLS = frozenset({"write_and_test", "run_tests"})


@dataclass
class ActiveRun:
    """Mutable per-run activity tracker shared between the strategy and nodes."""

    run_id: str
    manager: RunManager
    edited: bool = False
    tested: bool = False
    tests_failed: bool = False
    failure_reason: str = ""


_active: contextvars.ContextVar[ActiveRun | None] = contextvars.ContextVar(
    "run_manager_active_run", default=None
)


def set_active_run(run_id: str, manager: RunManager) -> contextvars.Token:
    """Mark a run as active for the current execution context."""
    return _active.set(ActiveRun(run_id=run_id, manager=manager))


def get_active_run() -> ActiveRun | None:
    """Return the active run tracker, or ``None`` when no run is active."""
    return _active.get()


def clear_active_run(token: contextvars.Token) -> None:
    """Restore the previous active-run context (never raises)."""
    try:
        _active.reset(token)
    except Exception:
        pass


def _safe_update(active: ActiveRun, state: RunState, **kwargs: object) -> RunState | None:
    """Attempt a state transition, swallowing any error (bad transition, store)."""
    try:
        active.manager.update_state(active.run_id, state, **kwargs)  # type: ignore[arg-type]
        return state
    except Exception:
        return None


def _test_outcome(result: str) -> tuple[bool, bool]:
    """Return ``(ran_tests, failed)`` parsed from a tool's JSON result string.

    ``write_and_test``/``run_tests`` serialise a dict with ``passed`` (bool|None)
    and, for writes, ``rolled_back`` (bool). We parse defensively and fall back to
    a substring check so a formatting change never throws.
    """
    try:
        data = json.loads(result)
        if isinstance(data, dict):
            passed = data.get("passed")
            rolled_back = bool(data.get("rolled_back"))
            if passed is None and not data.get("tests_run", True):
                return False, False  # write with tests skipped — no verdict
            return True, (passed is False or rolled_back)
    except Exception:
        pass
    low = (result or "").lower()
    if "rolled_back" in low or "passed" in low:
        return True, ("rolled_back\": true" in low or "passed\": false" in low)
    return False, False


def report_tool_activity(name: str, result: str) -> None:
    """Drive phase transitions from a single tool dispatch (called by nodes).

    Flag-gated at the call site. Idempotent for the Editing transition; the
    Testing transition happens the first time a test-bearing tool reports a
    verdict. Records the *latest* test outcome so a fix-and-retest sequence ends
    on the final verdict.
    """
    active = _active.get()
    if active is None:
        return
    try:
        state = active.manager.load_run(active.run_id).state
    except Exception:
        return

    if name in _EDIT_TOOLS and not active.edited:
        active.edited = True
        if state is RunState.Planning:
            moved = _safe_update(active, RunState.Editing, reason=f"editing via {name}")
            if moved is not None:
                state = moved

    if name in _TEST_TOOLS:
        ran, failed = _test_outcome(result)
        if ran:
            active.tested = True
            active.tests_failed = failed
            active.failure_reason = (
                f"{name} reported failing tests" if failed else ""
            )
            if state is RunState.Editing:
                _safe_update(active, RunState.Testing, reason=f"testing via {name}")

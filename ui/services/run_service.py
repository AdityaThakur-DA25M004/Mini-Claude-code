"""Run Manager wrapper: list/load runs, checkpoints, and lifecycle actions.

Backed by the process-wide :class:`RunManager` (durable ``SQLiteRunStore`` at
``.cache/run_manager.db``). The UI reads runs even when the Run Manager flag is
off — browsing persisted history needs no API spend.
"""

from __future__ import annotations

from agent.run_manager import (
    ACTIVE_STATES,
    Run,
    RunCheckpoint,
    RunState,
    get_run_manager,
)
from agent.run_manager.state_machine import is_valid_transition


def list_runs(limit: int = 100) -> list[Run]:
    """Most-recent-first list of persisted runs."""
    return get_run_manager()._store.list_runs(limit=limit)


def load_run(run_id: str) -> Run:
    """Load a single run by id."""
    return get_run_manager().load_run(run_id)


def latest_checkpoint(run_id: str) -> RunCheckpoint | None:
    """Most recent checkpoint for a run, if any."""
    return get_run_manager()._store.latest_checkpoint(run_id)


def can_pause(run: Run) -> bool:
    """True when the run may transition to Paused."""
    return run.state in ACTIVE_STATES and is_valid_transition(run.state, RunState.Paused)


def can_resume(run: Run) -> bool:
    """True when the run is paused and has a checkpoint to restore from."""
    return run.state is RunState.Paused and latest_checkpoint(run.run_id) is not None


def can_cancel(run: Run) -> bool:
    """True when the run may transition to Cancelled."""
    return run.state in ACTIVE_STATES and is_valid_transition(run.state, RunState.Cancelled)


def pause(run_id: str) -> Run:
    """Pause an active run."""
    return get_run_manager().pause(run_id, reason="paused from UI")


def resume(run_id: str) -> Run:
    """Resume a paused run from its latest checkpoint."""
    return get_run_manager().resume(run_id)


def cancel(run_id: str) -> Run:
    """Cancel an active run."""
    return get_run_manager().cancel(run_id, reason="cancelled from UI")

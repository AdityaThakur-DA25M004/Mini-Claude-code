"""RunManager — the durable lifecycle owner for runs.

The RunManager *owns* a run's lifecycle: it creates runs, enforces the state
machine, persists immutable snapshots and checkpoints, and emits standardized
lifecycle events on the Historian EventBus. It deliberately contains **no planner
logic**.

It does not call LangGraph directly. Work is driven through two injected seams
so neither the execution engine nor the lifecycle path is hardcoded:

    RunManager -> ExecutionStrategy -> ExecutionEngine -> LangGraph

* :class:`~agent.run_manager.execution.ExecutionEngine` makes LangGraph
  replaceable.
* :class:`~agent.run_manager.execution.ExecutionStrategy` lets a later Planner
  Stack own the transitions without modifying RunManager.

Dependencies (store, event bus, session-id provider) are injected, so the
manager is fully testable without the UI.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Any, TypeVar

from agent.historian.bus import get_event_bus
from agent.historian.context import get_session_id
from agent.historian.events import Event, EventBus, EventType
from agent.run_manager.cancellation import CancellationToken, RunCancelledError
from agent.run_manager.checkpoint import make_checkpoint, restore_run
from agent.run_manager.execution import (
    CallableExecutionEngine,
    ExecutionEngine,
    ExecutionStrategy,
    ToolAwareExecutionStrategy,
)
from agent.run_manager.models import Run, RunCheckpoint, RunState
from agent.run_manager.persistence import InMemoryRunStore, RunNotFoundError, RunStore
from agent.run_manager.state_machine import ACTIVE_STATES, TERMINAL_STATES, assert_transition

T = TypeVar("T")

_TOOL_NAME = "run_manager"


class RunManager:
    """Lifecycle owner for runs. Depends only on a :class:`RunStore`."""

    def __init__(
        self,
        store: RunStore | None = None,
        event_bus: EventBus | None = None,
        session_id_provider: Callable[[], str] | None = None,
    ) -> None:
        self._store: RunStore = store if store is not None else InMemoryRunStore()
        self._bus = event_bus if event_bus is not None else get_event_bus()
        self._session_id_provider = session_id_provider or get_session_id
        # In-memory live cancellation signals, keyed by run_id (not persisted).
        self._tokens: dict[str, CancellationToken] = {}
        self._tokens_lock = threading.Lock()

    # ── lifecycle ────────────────────────────────────────────────────────

    def create_run(
        self,
        goal: str,
        session_id: str | None = None,
        parent_run_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> Run:
        """Create a new run in the ``Pending`` state and persist it."""
        sid = session_id or self._session_id_provider()
        run = Run(
            session_id=sid,
            goal=goal,
            state=RunState.Pending,
            parent_run_id=parent_run_id,
            metadata=metadata or {},
        )
        self._store.create_run(run)
        self.get_cancellation_token(run.run_id)  # ensure a token exists
        self._emit(run, EventType.RunCreated, reason="run created", goal=goal)
        return run

    def load_run(self, run_id: str) -> Run:
        """Return the run, raising :class:`RunNotFoundError` if absent."""
        run = self._store.get_run(run_id)
        if run is None:
            raise RunNotFoundError(run_id)
        return run

    def update_state(
        self,
        run_id: str,
        new_state: RunState,
        *,
        reason: str | None = None,
        metadata: dict[str, Any] | None = None,
        **changes: Any,
    ) -> Run:
        """Validate and apply a state transition, persisting the new snapshot.

        ``reason`` and ``metadata`` enrich the emitted event (for Historian /
        telemetry / replay / UI timeline) without affecting persisted Run fields;
        ``**changes`` are explicit Run field overrides (e.g. ``failure_reason``).
        Emits a standardized :data:`EventType.RunStateChanged` plus a terminal
        event when entering a terminal state.
        """
        run = self.load_run(run_id)
        assert_transition(run.state, new_state, paused_from=run.paused_from)
        updated = run.with_state(new_state, **changes)
        self._store.update_run(updated)
        self._emit(
            updated,
            EventType.RunStateChanged,
            reason=reason,
            metadata=metadata,
            previous_state=run.state.value,
            new_state=new_state.value,
        )
        terminal_event = _TERMINAL_EVENTS.get(new_state)
        if terminal_event is not None:
            self._emit(updated, terminal_event, reason=reason, metadata=metadata)
        return updated

    def pause(
        self, run_id: str, *, reason: str | None = None, metadata: dict[str, Any] | None = None
    ) -> Run:
        """Transition an active run to ``Paused`` (records the prior state)."""
        run = self.load_run(run_id)
        assert_transition(run.state, RunState.Paused)
        updated = run.with_state(RunState.Paused)
        self._store.update_run(updated)
        self._emit(
            updated,
            EventType.RunPaused,
            reason=reason,
            metadata=metadata,
            previous_state=run.state.value,
            new_state=RunState.Paused.value,
            paused_from=updated.paused_from.value if updated.paused_from else None,
        )
        return updated

    def cancel(
        self, run_id: str, reason: str = "", *, metadata: dict[str, Any] | None = None
    ) -> Run:
        """Transition an active run to ``Cancelled`` and signal its token."""
        # Signal first so any in-flight execution can bail cooperatively.
        self.get_cancellation_token(run_id).cancel(reason)
        run = self.load_run(run_id)
        assert_transition(run.state, RunState.Cancelled)
        updated = run.with_state(RunState.Cancelled, failure_reason=reason or None)
        self._store.update_run(updated)
        self._emit(
            updated,
            EventType.RunCancelled,
            reason=reason,
            metadata=metadata,
            previous_state=run.state.value,
            new_state=RunState.Cancelled.value,
        )
        return updated

    def complete(
        self, run_id: str, *, reason: str | None = None, metadata: dict[str, Any] | None = None
    ) -> Run:
        """Convenience: transition to ``Completed`` (must be legal from state)."""
        return self.update_state(run_id, RunState.Completed, reason=reason, metadata=metadata)

    def fail(
        self, run_id: str, reason: str, *, metadata: dict[str, Any] | None = None
    ) -> Run:
        """Convenience: transition to ``Failed`` with a reason."""
        return self.update_state(
            run_id, RunState.Failed, reason=reason, metadata=metadata, failure_reason=reason
        )

    # ── cancellation ─────────────────────────────────────────────────────

    def get_cancellation_token(self, run_id: str) -> CancellationToken:
        """Return the run's live cancellation token, creating one if needed."""
        with self._tokens_lock:
            token = self._tokens.get(run_id)
            if token is None:
                token = CancellationToken()
                self._tokens[run_id] = token
            return token

    # ── checkpoints ──────────────────────────────────────────────────────

    def save_checkpoint(
        self,
        run_id: str,
        graph_state: dict[str, Any] | None = None,
        *,
        workspace_snapshot: dict[str, Any] | None = None,
        patch_queue: dict[str, Any] | None = None,
        context_bundle: dict[str, Any] | None = None,
    ) -> RunCheckpoint:
        """Persist a durable checkpoint and link it onto the run snapshot.

        The workspace/patch/context references are opaque in Phase 1 but accepted
        now so resume can later restore the complete execution state.
        """
        run = self.load_run(run_id)
        checkpoint = make_checkpoint(
            run,
            graph_state,
            workspace_snapshot=workspace_snapshot,
            patch_queue=patch_queue,
            context_bundle=context_bundle,
        )
        self._store.save_checkpoint(checkpoint)
        linked = run.model_copy(update={"checkpoint_id": checkpoint.checkpoint_id})
        self._store.update_run(linked)
        self._emit(linked, EventType.RunCheckpointed, checkpoint_id=checkpoint.checkpoint_id)
        return checkpoint

    def resume(self, run_id: str) -> Run:
        """Restore the latest checkpoint and resume a paused run.

        Loads the most recent checkpoint, rebuilds the Run, and (if the run is
        paused) transitions back to the active state it paused from.
        """
        checkpoint = self._store.latest_checkpoint(run_id)
        if checkpoint is None:
            raise RunNotFoundError(f"no checkpoint for run {run_id}")
        restored = restore_run(checkpoint)

        if restored.state is RunState.Paused and restored.paused_from is not None:
            target = restored.paused_from
            assert_transition(restored.state, target, paused_from=restored.paused_from)
            restored = restored.with_state(target)

        # Persist the restored snapshot (create if the run row is gone).
        try:
            self._store.update_run(restored)
        except RunNotFoundError:
            self._store.create_run(restored)
        self._emit(restored, EventType.RunResumed, checkpoint_id=checkpoint.checkpoint_id)
        return restored

    # ── execution ────────────────────────────────────────────────────────

    def execute(
        self,
        goal: str,
        executor: Callable[[], T] | None = None,
        *,
        engine: ExecutionEngine | None = None,
        execution_strategy: ExecutionStrategy | None = None,
        session_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> Any:
        """Create a run and drive it via an injected strategy + engine.

        Pass either ``executor`` (a zero-arg callable wrapping the LangGraph call,
        wrapped in a default engine) or a full ``engine``. ``execution_strategy``
        defaults to :class:`ToolAwareExecutionStrategy`, which drives phase
        transitions from real tool activity and verifies test outcomes; the Planner
        Stack can inject its own to own the transitions. On cancellation the run
        is marked Cancelled; on any other error it is marked Failed; both re-raise.
        """
        if engine is None:
            if executor is None:
                raise ValueError("execute() requires either 'executor' or 'engine'")
            engine = CallableExecutionEngine(executor)
        strategy = execution_strategy or ToolAwareExecutionStrategy()

        run = self.create_run(goal, session_id=session_id, metadata=metadata)
        try:
            return strategy.execute(run, self, engine)
        except RunCancelledError as exc:
            self._finalize(run.run_id, RunState.Cancelled, exc.reason)
            raise
        except Exception as exc:  # noqa: BLE001 — re-raised below
            self._finalize(run.run_id, RunState.Failed, str(exc))
            raise

    # ── helpers ──────────────────────────────────────────────────────────

    def _finalize(self, run_id: str, terminal: RunState, reason: str) -> None:
        """Drive an unfinished run to a terminal state, ignoring if already done."""
        run = self.load_run(run_id)
        if terminal is RunState.Cancelled and run.state in ACTIVE_STATES:
            self.cancel(run_id, reason=reason)
        elif terminal is RunState.Failed and run.state not in TERMINAL_STATES:
            self.fail(run_id, reason=reason)

    def _emit(
        self,
        run: Run,
        event_type: EventType,
        *,
        reason: str | None = None,
        metadata: dict[str, Any] | None = None,
        **extra: Any,
    ) -> None:
        """Publish a standardized lifecycle event payload to the bus."""
        payload: dict[str, Any] = {
            "run_id": run.run_id,
            "correlation_id": run.correlation_id,
            "state": run.state.value,
            "timestamp": run.updated_at,
        }
        if reason is not None:
            payload["reason"] = reason
        if metadata:
            payload["metadata"] = dict(metadata)
        payload.update(extra)
        self._bus.publish(
            Event(
                session_id=run.session_id,
                tool_name=_TOOL_NAME,
                event_type=event_type,
                metadata=payload,
            )
        )


_TERMINAL_EVENTS: dict[RunState, EventType] = {
    RunState.Completed: EventType.RunCompleted,
    RunState.Failed: EventType.RunFailed,
    RunState.Cancelled: EventType.RunCancelled,
}


# ── process-wide singleton (mirrors agent/historian/instance.py) ─────────────

_run_manager: RunManager | None = None


def get_run_manager(store: RunStore | None = None) -> RunManager:
    """Return the process-wide RunManager, creating it on first call.

    On first creation, defaults to a durable :class:`SQLiteRunStore` unless a
    store is injected. Subsequent calls return the existing instance.
    """
    global _run_manager
    if _run_manager is None:
        if store is None:
            from pathlib import Path

            from agent.run_manager.persistence import SQLiteRunStore

            db_path = Path(__file__).resolve().parent.parent.parent / ".cache" / "run_manager.db"
            store = SQLiteRunStore(db_path)
        _run_manager = RunManager(store=store)
    return _run_manager


def reset_run_manager() -> None:
    """Drop the global RunManager (for tests)."""
    global _run_manager
    _run_manager = None

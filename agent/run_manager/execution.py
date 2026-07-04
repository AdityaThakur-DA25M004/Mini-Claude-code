"""Execution engine + strategy abstractions for the Run Manager.

Two seams keep the Run Manager from being permanently coupled to LangGraph and
from hardcoding the lifecycle path:

* :class:`ExecutionEngine` — *what* actually runs a step. Today a callable wraps
  LangGraph; tomorrow a real ``ExecutionEngine`` makes LangGraph replaceable:

      RunManager -> ExecutionEngine -> LangGraph

* :class:`ExecutionStrategy` — *how* the lifecycle is driven (which state
  transitions happen, in what order). Phase 1 ships a coarse default; later the
  Planner Stack can own transitions by injecting its own strategy, with no
  change to RunManager.

Both are injected into ``RunManager.execute``.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any, Protocol, runtime_checkable

from agent.run_manager.models import Run, RunState

if TYPE_CHECKING:  # avoid a circular import at runtime
    from agent.run_manager.manager import RunManager


@runtime_checkable
class ExecutionEngine(Protocol):
    """Runs the actual work for a run and returns its result.

    The Run Manager treats the result as opaque. The default implementation
    wraps a plain callable (the current LangGraph invocation).
    """

    def run(self, run: Run) -> Any: ...


class CallableExecutionEngine:
    """Adapts a zero-arg callable (e.g. ``lambda: graph.invoke(...)``) to the
    :class:`ExecutionEngine` interface, preserving today's call sites."""

    def __init__(self, fn: Callable[[], Any]) -> None:
        self._fn = fn

    def run(self, run: Run) -> Any:  # noqa: ARG002 — run is part of the protocol
        return self._fn()


@runtime_checkable
class ExecutionStrategy(Protocol):
    """Drives a run's lifecycle transitions around an :class:`ExecutionEngine`."""

    def execute(self, run: Run, manager: RunManager, engine: ExecutionEngine) -> Any: ...


class DefaultExecutionStrategy:
    """Coarse Phase 1 strategy: walk one representative legal happy path.

    Planning -> [engine runs] -> Editing -> Testing -> Verifying -> Completed.
    The cancellation token is polled at each transition boundary; an engine error
    propagates so the Run Manager can mark the run Failed.
    """

    SUCCESS_PATH: tuple[RunState, ...] = (
        RunState.Editing,
        RunState.Testing,
        RunState.Verifying,
        RunState.Completed,
    )

    def execute(self, run: Run, manager: RunManager, engine: ExecutionEngine) -> Any:
        token = manager.get_cancellation_token(run.run_id)

        manager.update_state(run.run_id, RunState.Planning, reason="run started")
        token.raise_if_cancelled()

        result = engine.run(run)

        for state in self.SUCCESS_PATH:
            token.raise_if_cancelled()
            manager.update_state(run.run_id, state)
        return result


class ToolAwareExecutionStrategy:
    """Strategy that drives phases from *real* tool activity, then verifies.

    Unlike :class:`DefaultExecutionStrategy` (which walks a canned success path),
    this strategy installs an :mod:`agent.run_manager.active_run` scope so that
    ``agent/nodes.call_tools`` transitions the run to ``Editing``/``Testing`` at
    the moment those tools actually run. After the engine returns it closes the
    plan→edit→test→**verify** cycle: it advances to ``Verifying`` and finalises to
    ``Completed`` only when the recorded tests passed, otherwise ``Failed`` with
    the captured reason. A turn that made no edits (a Q&A/analysis turn) falls back
    to the minimal legal path so it still completes.
    """

    #: Legal Editing→Testing→Verifying→Completed path, reused for the no-edit turn.
    READONLY_PATH: tuple[RunState, ...] = (
        RunState.Editing,
        RunState.Testing,
        RunState.Verifying,
        RunState.Completed,
    )

    def execute(self, run: Run, manager: RunManager, engine: ExecutionEngine) -> Any:
        from agent.run_manager.active_run import (
            clear_active_run,
            get_active_run,
            set_active_run,
        )

        token = manager.get_cancellation_token(run.run_id)
        manager.update_state(run.run_id, RunState.Planning, reason="analyzing request")
        token.raise_if_cancelled()

        scope = set_active_run(run.run_id, manager)
        try:
            result = engine.run(run)
            tracker = get_active_run()
        finally:
            clear_active_run(scope)
        token.raise_if_cancelled()

        edited = bool(tracker and tracker.edited)
        tests_failed = bool(tracker and tracker.tests_failed)
        failure_reason = (tracker.failure_reason if tracker else "") or "tests failed"

        current = manager.load_run(run.run_id).state
        if edited:
            self._advance_to_verifying(manager, run.run_id, current, token)
            if tests_failed:
                manager.fail(run.run_id, reason=failure_reason)
            else:
                manager.complete(run.run_id, reason="verified — tests passed")
        else:
            # No code changes this turn; traverse the minimal legal path to complete.
            for state in self.READONLY_PATH:
                token.raise_if_cancelled()
                reason = "no code changes this turn" if state is RunState.Editing else None
                manager.update_state(run.run_id, state, reason=reason)
        return result

    @staticmethod
    def _advance_to_verifying(
        manager: RunManager, run_id: str, current: RunState, token: Any
    ) -> None:
        """Walk the legal path from ``current`` up to ``Verifying``."""
        # Editing → Testing → Verifying (skip legs already taken during execution).
        path: tuple[RunState, ...]
        if current is RunState.Editing:
            path = (RunState.Testing, RunState.Verifying)
        elif current is RunState.Testing:
            path = (RunState.Verifying,)
        elif current is RunState.Reviewing:
            path = (RunState.Verifying,)
        elif current is RunState.Planning:
            # Edited flag set but never left Planning (defensive): full path.
            path = (RunState.Editing, RunState.Testing, RunState.Verifying)
        else:
            path = ()
        for state in path:
            token.raise_if_cancelled()
            manager.update_state(run_id, state)

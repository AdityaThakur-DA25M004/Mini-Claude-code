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

from typing import TYPE_CHECKING, Any, Callable, Protocol, runtime_checkable

from agent.run_manager.cancellation import RunCancelledError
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

    def execute(self, run: Run, manager: "RunManager", engine: ExecutionEngine) -> Any: ...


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

    def execute(self, run: Run, manager: "RunManager", engine: ExecutionEngine) -> Any:
        token = manager.get_cancellation_token(run.run_id)

        manager.update_state(run.run_id, RunState.Planning, reason="run started")
        token.raise_if_cancelled()

        result = engine.run(run)

        for state in self.SUCCESS_PATH:
            token.raise_if_cancelled()
            manager.update_state(run.run_id, state)
        return result

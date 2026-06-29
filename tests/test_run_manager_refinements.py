"""Tests for the V2.1 forward-compat refinements: injected execution strategy /
engine, transition metadata, standardized payloads, cancellation tokens, and
checkpoint workspace references."""

from __future__ import annotations

import pytest

from agent.historian.bus import get_event_bus, reset_event_bus
from agent.historian.context import set_session_id
from agent.historian.events import Event, EventType
from agent.run_manager.cancellation import CancellationToken, RunCancelledError
from agent.run_manager.execution import (
    CallableExecutionEngine,
    DefaultExecutionStrategy,
    ExecutionEngine,
)
from agent.run_manager.manager import RunManager, reset_run_manager
from agent.run_manager.models import Run, RunState
from agent.run_manager.persistence import InMemoryRunStore


@pytest.fixture(autouse=True)
def _fresh_bus():
    reset_event_bus()
    set_session_id("test-session")
    reset_run_manager()
    yield
    reset_event_bus()
    reset_run_manager()


def _collect_events() -> list[Event]:
    events: list[Event] = []
    get_event_bus().subscribe(events.append)
    return events


@pytest.fixture
def manager() -> RunManager:
    return RunManager(store=InMemoryRunStore())


# 1. execute() as an orchestration hook ──────────────────────────────────────


class TestExecutionStrategyInjection:
    def test_custom_strategy_owns_transitions(self, manager: RunManager) -> None:
        seen: list[RunState] = []

        class OnlyPlanThenComplete:
            def execute(self, run, mgr, engine):
                mgr.update_state(run.run_id, RunState.Planning)
                result = engine.run(run)
                mgr.update_state(run.run_id, RunState.WaitingApproval)
                mgr.update_state(run.run_id, RunState.Cancelled, reason="custom")
                seen.append(mgr.load_run(run.run_id).state)
                return result

        out = manager.execute(
            "g", executor=lambda: "done", execution_strategy=OnlyPlanThenComplete()
        )
        assert out == "done"
        assert seen == [RunState.Cancelled]

    def test_custom_engine_replaces_callable(self, manager: RunManager) -> None:
        class FakeEngine:
            def __init__(self) -> None:
                self.ran_for: str | None = None

            def run(self, run: Run):
                self.ran_for = run.run_id
                return {"ok": True}

        engine = FakeEngine()
        assert isinstance(engine, ExecutionEngine)  # structural check
        out = manager.execute("g", engine=engine)
        assert out == {"ok": True}
        assert engine.ran_for is not None

    def test_execute_requires_executor_or_engine(self, manager: RunManager) -> None:
        with pytest.raises(ValueError):
            manager.execute("g")

    def test_default_strategy_reaches_completed(self, manager: RunManager) -> None:
        manager.execute("g", executor=lambda: None, execution_strategy=DefaultExecutionStrategy())
        assert manager._store.list_runs()[0].state is RunState.Completed


# 2. Transition metadata ──────────────────────────────────────────────────────


class TestTransitionMetadata:
    def test_reason_and_metadata_in_event(self, manager: RunManager) -> None:
        run = manager.create_run("g")
        events = _collect_events()
        manager.update_state(
            run.run_id,
            RunState.Planning,
            reason="Patch applied",
            metadata={"planner_revision": 3, "task_id": "t-1"},
        )
        changed = next(e for e in events if e.event_type is EventType.RunStateChanged)
        assert changed.metadata["reason"] == "Patch applied"
        assert changed.metadata["metadata"] == {"planner_revision": 3, "task_id": "t-1"}

    def test_metadata_does_not_pollute_persisted_run(self, manager: RunManager) -> None:
        run = manager.create_run("g")
        manager.update_state(run.run_id, RunState.Planning, metadata={"x": 1})
        assert manager.load_run(run.run_id).metadata == {}


# 5. Standardized payloads ────────────────────────────────────────────────────


class TestStandardizedPayloads:
    def test_state_changed_payload_shape(self, manager: RunManager) -> None:
        run = manager.create_run("g")
        events = _collect_events()
        manager.update_state(run.run_id, RunState.Planning, reason="go")
        changed = next(e for e in events if e.event_type is EventType.RunStateChanged)
        for key in ("run_id", "correlation_id", "previous_state", "new_state", "timestamp", "reason"):
            assert key in changed.metadata
        assert changed.metadata["correlation_id"] == run.correlation_id


# 6. Cancellation token ───────────────────────────────────────────────────────


class TestCancellationToken:
    def test_token_basics(self) -> None:
        token = CancellationToken()
        assert not token.cancelled
        token.cancel("stop")
        assert token.cancelled
        assert token.reason == "stop"
        with pytest.raises(RunCancelledError):
            token.raise_if_cancelled()

    def test_manager_token_is_stable_per_run(self, manager: RunManager) -> None:
        run = manager.create_run("g")
        assert manager.get_cancellation_token(run.run_id) is manager.get_cancellation_token(
            run.run_id
        )

    def test_cancel_signals_token(self, manager: RunManager) -> None:
        run = manager.create_run("g")
        manager.update_state(run.run_id, RunState.Planning)
        manager.cancel(run.run_id, reason="user")
        assert manager.get_cancellation_token(run.run_id).cancelled

    def test_strategy_aborts_when_cancelled_mid_run(self, manager: RunManager) -> None:
        # Engine cancels its own run while executing; the default strategy polls
        # the token at the next boundary and aborts -> run ends Cancelled.
        def engine_body(run: Run):
            manager.get_cancellation_token(run.run_id).cancel("aborted mid-run")
            return "partial"

        with pytest.raises(RunCancelledError):
            manager.execute("g", engine=_RunAwareEngine(engine_body))
        assert manager._store.list_runs()[0].state is RunState.Cancelled


class _RunAwareEngine:
    """Test engine that passes the Run to its body (unlike CallableExecutionEngine)."""

    def __init__(self, body) -> None:
        self._body = body

    def run(self, run: Run):
        return self._body(run)


# 3. Checkpoint references workspace / patch / context ────────────────────────


class TestCheckpointReferences:
    def test_checkpoint_carries_workspace_refs(self, manager: RunManager) -> None:
        run = manager.create_run("g")
        cp = manager.save_checkpoint(
            run.run_id,
            {"messages": [1]},
            workspace_snapshot={"files": ["a.py"]},
            patch_queue={"pending": 2},
            context_bundle={"tokens": 100},
        )
        loaded = manager._store.load_checkpoint(cp.checkpoint_id)
        assert loaded.workspace_snapshot == {"files": ["a.py"]}
        assert loaded.patch_queue == {"pending": 2}
        assert loaded.context_bundle == {"tokens": 100}

    def test_checkpoint_refs_default_empty(self, manager: RunManager) -> None:
        run = manager.create_run("g")
        cp = manager.save_checkpoint(run.run_id)
        assert cp.workspace_snapshot == {}
        assert cp.patch_queue == {}
        assert cp.context_bundle == {}


# 7. Run schema versioning ────────────────────────────────────────────────────


class TestRunSchemaVersion:
    def test_run_has_schema_version(self, manager: RunManager) -> None:
        run = manager.create_run("g")
        assert run.schema_version == 1
        # Survives a persistence round-trip.
        assert manager.load_run(run.run_id).schema_version == 1

"""Tests for the RunManager lifecycle owner."""

from __future__ import annotations

import pytest

from agent.historian.bus import get_event_bus, reset_event_bus
from agent.historian.context import set_session_id
from agent.historian.events import Event, EventType
from agent.run_manager.manager import RunManager, get_run_manager, reset_run_manager
from agent.run_manager.models import RunState
from agent.run_manager.persistence import InMemoryRunStore
from agent.run_manager.state_machine import InvalidTransitionError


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


class TestCreateRun:
    def test_create_run_pending_and_persisted(self, manager: RunManager) -> None:
        run = manager.create_run("build a thing")
        assert run.state is RunState.Pending
        assert run.goal == "build a thing"
        assert manager.load_run(run.run_id) == run

    def test_create_run_uses_session_provider(self) -> None:
        mgr = RunManager(store=InMemoryRunStore(), session_id_provider=lambda: "sess-x")
        run = mgr.create_run("g")
        assert run.session_id == "sess-x"

    def test_create_emits_event(self, manager: RunManager) -> None:
        events = _collect_events()
        run = manager.create_run("g")
        assert events[0].event_type is EventType.RunCreated
        assert events[0].metadata["run_id"] == run.run_id


class TestTransitions:
    def test_update_state_valid(self, manager: RunManager) -> None:
        run = manager.create_run("g")
        moved = manager.update_state(run.run_id, RunState.Planning)
        assert moved.state is RunState.Planning
        assert manager.load_run(run.run_id).state is RunState.Planning

    def test_update_state_emits_state_changed(self, manager: RunManager) -> None:
        run = manager.create_run("g")
        events = _collect_events()
        manager.update_state(run.run_id, RunState.Planning)
        changed = [e for e in events if e.event_type is EventType.RunStateChanged]
        assert changed[0].metadata["previous_state"] == "Pending"
        assert changed[0].metadata["new_state"] == "Planning"
        assert "correlation_id" in changed[0].metadata
        assert "timestamp" in changed[0].metadata

    def test_illegal_transition_raises_and_does_not_persist(self, manager: RunManager) -> None:
        run = manager.create_run("g")
        with pytest.raises(InvalidTransitionError):
            manager.update_state(run.run_id, RunState.Completed)
        assert manager.load_run(run.run_id).state is RunState.Pending

    def test_pause_and_resume(self, manager: RunManager) -> None:
        run = manager.create_run("g")
        manager.update_state(run.run_id, RunState.Planning)
        manager.update_state(run.run_id, RunState.Editing)
        paused = manager.pause(run.run_id)
        assert paused.state is RunState.Paused
        assert paused.paused_from is RunState.Editing
        manager.save_checkpoint(run.run_id, {"messages": ["x"]})
        resumed = manager.resume(run.run_id)
        assert resumed.state is RunState.Editing

    def test_cancel(self, manager: RunManager) -> None:
        run = manager.create_run("g")
        manager.update_state(run.run_id, RunState.Planning)
        cancelled = manager.cancel(run.run_id, reason="user abort")
        assert cancelled.state is RunState.Cancelled
        assert cancelled.failure_reason == "user abort"

    def test_terminal_event_emitted_on_complete(self, manager: RunManager) -> None:
        run = manager.create_run("g")
        for s in (RunState.Planning, RunState.Editing, RunState.Testing, RunState.Verifying):
            manager.update_state(run.run_id, s)
        events = _collect_events()
        manager.update_state(run.run_id, RunState.Completed)
        types = [e.event_type for e in events]
        assert EventType.RunCompleted in types


class TestCheckpoints:
    def test_save_checkpoint_links_run(self, manager: RunManager) -> None:
        run = manager.create_run("g")
        cp = manager.save_checkpoint(run.run_id, {"messages": [1]})
        assert manager.load_run(run.run_id).checkpoint_id == cp.checkpoint_id

    def test_checkpoint_emits_event(self, manager: RunManager) -> None:
        run = manager.create_run("g")
        events = _collect_events()
        manager.save_checkpoint(run.run_id)
        assert any(e.event_type is EventType.RunCheckpointed for e in events)


class TestExecute:
    def test_execute_success_completes(self, manager: RunManager) -> None:
        calls = []
        result = manager.execute("g", executor=lambda: calls.append("ran") or "ok")
        assert result == "ok"
        assert calls == ["ran"]
        # Verify the run reached Completed via the store.
        last = manager._store.list_runs()[0]
        assert last.state is RunState.Completed

    def test_execute_failure_marks_failed_and_reraises(self, manager: RunManager) -> None:
        def boom() -> None:
            raise ValueError("kaboom")

        with pytest.raises(ValueError, match="kaboom"):
            manager.execute("g", executor=boom)
        last = manager._store.list_runs()[0]
        assert last.state is RunState.Failed
        assert "kaboom" in (last.failure_reason or "")

    def test_execute_emits_full_lifecycle(self, manager: RunManager) -> None:
        events = _collect_events()
        manager.execute("g", executor=lambda: None)
        types = [e.event_type for e in events]
        assert types[0] is EventType.RunCreated
        assert EventType.RunStateChanged in types
        assert EventType.RunCompleted in types


class TestSingleton:
    def test_get_run_manager_is_cached(self) -> None:
        store = InMemoryRunStore()
        a = get_run_manager(store=store)
        b = get_run_manager()
        assert a is b

    def test_reset_run_manager(self) -> None:
        a = get_run_manager(store=InMemoryRunStore())
        reset_run_manager()
        b = get_run_manager(store=InMemoryRunStore())
        assert a is not b

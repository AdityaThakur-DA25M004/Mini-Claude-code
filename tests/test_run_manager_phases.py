"""Tests for tool-driven phase tracking (ToolAwareExecutionStrategy + active_run).

These prove the plan→edit→test→verify cycle the plan's Priority 2 calls for:
the Run Manager now reflects *real* tool activity instead of a start/end bracket,
and finalises to Completed vs Failed based on the recorded test outcome.
No API calls — the "engine" simulates what agent/nodes.call_tools reports.
"""

from __future__ import annotations

import json

import pytest

from agent.historian.bus import get_event_bus, reset_event_bus
from agent.historian.context import set_session_id
from agent.historian.events import Event, EventType
from agent.run_manager.active_run import report_tool_activity
from agent.run_manager.manager import RunManager, reset_run_manager
from agent.run_manager.models import RunState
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


def _manager() -> RunManager:
    return RunManager(store=InMemoryRunStore())


def _write_result(passed: bool) -> str:
    return json.dumps(
        {"written": True, "tests_run": True, "passed": passed, "rolled_back": not passed}
    )


def _state_sequence(events: list[Event]) -> list[str]:
    return [
        str(e.metadata.get("new_state"))
        for e in events
        if e.event_type is EventType.RunStateChanged
    ]


class TestToolAwarePhases:
    def test_passing_edit_completes_through_editing_testing_verifying(self) -> None:
        mgr = _manager()
        events = _collect_events()

        def engine_fn() -> str:
            report_tool_activity("write_and_test", _write_result(passed=True))
            return "done"

        result = mgr.execute("g", executor=engine_fn)

        assert result == "done"
        run = mgr._store.list_runs()[0]
        assert run.state is RunState.Completed
        seq = _state_sequence(events)
        # Real phases were emitted, in order, driven by the tool.
        assert "Editing" in seq and "Testing" in seq and "Verifying" in seq
        assert seq.index("Editing") < seq.index("Testing") < seq.index("Verifying")
        assert EventType.RunCompleted in [e.event_type for e in events]

    def test_failing_edit_marks_failed_with_reason(self) -> None:
        mgr = _manager()

        def engine_fn() -> None:
            report_tool_activity("write_and_test", _write_result(passed=False))

        mgr.execute("g", executor=engine_fn)

        run = mgr._store.list_runs()[0]
        assert run.state is RunState.Failed
        assert "test" in (run.failure_reason or "").lower()

    def test_fix_after_failure_ends_completed(self) -> None:
        """A fix-and-retest sequence ends on the final (passing) verdict."""
        mgr = _manager()

        def engine_fn() -> None:
            report_tool_activity("write_and_test", _write_result(passed=False))
            report_tool_activity("write_and_test", _write_result(passed=True))

        mgr.execute("g", executor=engine_fn)
        assert mgr._store.list_runs()[0].state is RunState.Completed

    def test_readonly_turn_completes_without_real_edit(self) -> None:
        mgr = _manager()
        events = _collect_events()

        result = mgr.execute("explain this code", executor=lambda: "an explanation")

        assert result == "an explanation"
        run = mgr._store.list_runs()[0]
        assert run.state is RunState.Completed
        # The synthetic Editing leg is tagged so the timeline stays honest.
        editing = [
            e for e in events
            if e.event_type is EventType.RunStateChanged
            and e.metadata.get("new_state") == "Editing"
        ]
        assert editing and editing[0].metadata.get("reason") == "no code changes this turn"

    def test_run_tests_only_still_verifies(self) -> None:
        """edit_file then run_tests (separate tools) still drives the cycle."""
        mgr = _manager()

        def engine_fn() -> None:
            report_tool_activity("edit_file", "wrote file")
            report_tool_activity("run_tests", json.dumps({"passed": True}))

        mgr.execute("g", executor=engine_fn)
        assert mgr._store.list_runs()[0].state is RunState.Completed

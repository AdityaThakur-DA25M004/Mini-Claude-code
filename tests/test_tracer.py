"""Tests for EvalTracer — pure unit tests, no API calls."""

from __future__ import annotations

import time

import pytest

from agent.historian.bus import EventBus
from agent.historian.events import Event, EventType
from evaluation.tracer import EvalTracer


# ── helpers ───────────────────────────────────────────────────────────────────


def _evt(event_type: EventType, metadata: dict | None = None, ts: float | None = None) -> Event:
    return Event(
        session_id="test",
        tool_name="tracer_test",
        event_type=event_type,
        metadata=metadata or {},
        timestamp=ts if ts is not None else time.time(),
    )


# ── subscribe / unsubscribe ───────────────────────────────────────────────────


class TestSubscription:
    def test_subscribe_captures_events(self) -> None:
        bus = EventBus()
        tracer = EvalTracer()
        tracer.subscribe(bus)
        bus.publish(_evt(EventType.RunCreated))
        bus.publish(_evt(EventType.RunCompleted))
        assert len(tracer.events) == 2

    def test_unsubscribe_stops_capturing(self) -> None:
        bus = EventBus()
        tracer = EvalTracer()
        tracer.subscribe(bus)
        bus.publish(_evt(EventType.RunCreated))
        tracer.unsubscribe(bus)
        bus.publish(_evt(EventType.RunCompleted))
        assert len(tracer.events) == 1

    def test_reset_clears_everything(self) -> None:
        bus = EventBus()
        tracer = EvalTracer()
        tracer.subscribe(bus)
        bus.publish(_evt(EventType.RunCreated))
        tracer.reset()
        assert len(tracer.events) == 0

    def test_multiple_tracers_independent(self) -> None:
        bus = EventBus()
        t1, t2 = EvalTracer(), EvalTracer()
        t1.subscribe(bus)
        t2.subscribe(bus)
        bus.publish(_evt(EventType.RunCreated))
        assert len(t1.events) == 1
        assert len(t2.events) == 1


# ── stage timings ─────────────────────────────────────────────────────────────


class TestStageTiming:
    def test_planning_duration(self) -> None:
        bus = EventBus()
        tracer = EvalTracer()
        tracer.subscribe(bus)
        t0 = time.time()
        bus.publish(_evt(EventType.PlanningStarted, ts=t0))
        bus.publish(_evt(EventType.ExecutionPlanCreated, ts=t0 + 0.5))
        assert tracer.stage_duration_ms("planning") == pytest.approx(500.0, abs=1.0)

    def test_run_manager_duration(self) -> None:
        bus = EventBus()
        tracer = EvalTracer()
        tracer.subscribe(bus)
        t0 = time.time()
        bus.publish(_evt(EventType.RunCreated, ts=t0))
        bus.publish(_evt(EventType.RunCompleted, ts=t0 + 1.0))
        assert tracer.stage_duration_ms("run_manager") == pytest.approx(1000.0, abs=1.0)

    def test_context_duration(self) -> None:
        bus = EventBus()
        tracer = EvalTracer()
        tracer.subscribe(bus)
        t0 = time.time()
        bus.publish(_evt(EventType.ContextBuildStarted, ts=t0))
        bus.publish(_evt(EventType.ContextBuilt, ts=t0 + 0.2))
        assert tracer.stage_duration_ms("context") == pytest.approx(200.0, abs=1.0)

    def test_tool_execution_duration(self) -> None:
        bus = EventBus()
        tracer = EvalTracer()
        tracer.subscribe(bus)
        t0 = time.time()
        bus.publish(_evt(EventType.ToolExecutionStarted, ts=t0))
        bus.publish(_evt(EventType.ToolExecutionCompleted, ts=t0 + 0.05))
        assert tracer.stage_duration_ms("tool_execution") == pytest.approx(50.0, abs=1.0)

    def test_stage_duration_zero_when_no_events(self) -> None:
        tracer = EvalTracer()
        assert tracer.stage_duration_ms("planning") == 0.0
        assert tracer.stage_duration_ms("context") == 0.0

    def test_stage_duration_zero_when_only_start(self) -> None:
        bus = EventBus()
        tracer = EvalTracer()
        tracer.subscribe(bus)
        bus.publish(_evt(EventType.PlanningStarted))
        assert tracer.stage_duration_ms("planning") == 0.0

    def test_repository_point_event(self) -> None:
        bus = EventBus()
        tracer = EvalTracer()
        tracer.subscribe(bus)
        bus.publish(_evt(EventType.RepositoryParsed, {"files": 10}))
        assert tracer.stage_duration_ms("repository") == 0.0  # point = start==end

    def test_first_start_wins(self) -> None:
        bus = EventBus()
        tracer = EvalTracer()
        tracer.subscribe(bus)
        t0 = time.time()
        bus.publish(_evt(EventType.PlanningStarted, ts=t0))
        bus.publish(_evt(EventType.PlanningStarted, ts=t0 + 1.0))  # second start ignored
        bus.publish(_evt(EventType.ExecutionPlanCreated, ts=t0 + 2.0))
        assert tracer.stage_duration_ms("planning") == pytest.approx(2000.0, abs=1.0)


# ── queries ───────────────────────────────────────────────────────────────────


class TestQueries:
    def test_selected_tool_from_event(self) -> None:
        bus = EventBus()
        tracer = EvalTracer()
        tracer.subscribe(bus)
        bus.publish(_evt(EventType.ToolSelected, {"tool_name": "read_file"}))
        assert tracer.selected_tool() == "read_file"

    def test_selected_tool_last_wins(self) -> None:
        bus = EventBus()
        tracer = EvalTracer()
        tracer.subscribe(bus)
        bus.publish(_evt(EventType.ToolSelected, {"tool_name": "read_file"}))
        bus.publish(_evt(EventType.ToolSelected, {"tool_name": "write_and_test"}))
        assert tracer.selected_tool() == "write_and_test"

    def test_selected_tool_empty_when_none(self) -> None:
        tracer = EvalTracer()
        assert tracer.selected_tool() == ""

    def test_retrieved_files_from_event(self) -> None:
        bus = EventBus()
        tracer = EvalTracer()
        tracer.subscribe(bus)
        bus.publish(_evt(EventType.RepositoryParsed, {"files": 42}))
        assert tracer.retrieved_files() == 42

    def test_retrieved_files_zero_when_none(self) -> None:
        tracer = EvalTracer()
        assert tracer.retrieved_files() == 0

    def test_events_as_dicts_structure(self) -> None:
        bus = EventBus()
        tracer = EvalTracer()
        tracer.subscribe(bus)
        bus.publish(_evt(EventType.RunCreated, {"run_id": "r1"}))
        dicts = tracer.events_as_dicts()
        assert len(dicts) == 1
        d = dicts[0]
        assert d["event_type"] == "RunCreated"
        assert d["metadata"]["run_id"] == "r1"
        assert "timestamp" in d
        assert "tool_name" in d

    def test_build_stages_returns_list(self) -> None:
        bus = EventBus()
        tracer = EvalTracer()
        tracer.subscribe(bus)
        t0 = time.time()
        bus.publish(_evt(EventType.PlanningStarted, ts=t0))
        bus.publish(_evt(EventType.ExecutionPlanCreated, ts=t0 + 0.1))
        stages = tracer.build_stages()
        assert len(stages) == 1
        assert stages[0]["stage"] == "planning"
        assert stages[0]["duration_ms"] > 0

    def test_build_stages_empty_when_no_events(self) -> None:
        tracer = EvalTracer()
        assert tracer.build_stages() == []

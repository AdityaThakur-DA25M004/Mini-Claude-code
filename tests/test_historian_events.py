"""Phase 1 tests — Event model and EventBus."""

from __future__ import annotations

import time

import pytest
from pydantic import ValidationError

from agent.historian.events import Event, EventBus, EventType

# ── Event model tests ────────────────────────────────────────────────────────


class TestEvent:

    def test_required_fields(self) -> None:
        event = Event(
            session_id="s1",
            tool_name="read_file",
            event_type=EventType.FileRead,
        )
        assert event.session_id == "s1"
        assert event.tool_name == "read_file"
        assert event.event_type == EventType.FileRead
        assert isinstance(event.timestamp, float)
        assert event.metadata == {}

    def test_timestamp_defaults_to_now(self) -> None:
        before = time.time()
        event = Event(
            session_id="s1",
            tool_name="read_file",
            event_type=EventType.FileRead,
        )
        after = time.time()
        assert before <= event.timestamp <= after

    def test_explicit_timestamp(self) -> None:
        event = Event(
            timestamp=1000.0,
            session_id="s1",
            tool_name="read_file",
            event_type=EventType.FileRead,
        )
        assert event.timestamp == 1000.0

    def test_metadata_preserved(self) -> None:
        meta = {"file": "auth.py", "lines_added": 28, "reason": "JWT validation"}
        event = Event(
            session_id="s1",
            tool_name="write_file",
            event_type=EventType.FileWrite,
            metadata=meta,
        )
        assert event.metadata == meta

    def test_missing_required_field_raises(self) -> None:
        with pytest.raises(ValidationError):
            Event(session_id="s1", tool_name="read_file")  # type: ignore[call-arg]

    def test_invalid_event_type_raises(self) -> None:
        with pytest.raises(ValidationError):
            Event(
                session_id="s1",
                tool_name="read_file",
                event_type="NotARealType",  # type: ignore[arg-type]
            )

    def test_all_event_types_exist(self) -> None:
        expected = {
            "RepositorySearch", "FileRead", "FileWrite", "PatchApplied",
            "TestRun", "ReviewRun", "Error", "Retry",
            "SummaryCreated", "ArchitectureDecision",
            # Run lifecycle events (Architecture V2.1, Phase 1).
            "RunCreated", "RunStateChanged", "RunCheckpointed", "RunResumed",
            "RunPaused", "RunCancelled", "RunCompleted", "RunFailed",
            # Context Manager events (Architecture V2.1, Phase 2).
            "ContextBuildStarted", "ContextBuilt", "ContextCompressed",
            "ContextCacheHit", "ContextCacheMiss",
            # Planner Stack events (Architecture V2.1, Phase 3).
            "PlanningStarted", "GoalCreated", "TasksDecomposed",
            "ExecutionPlanCreated", "RecoveryPlanCreated",
            "ReflectionCompleted", "VerificationGateEvaluated",
            # Repository Intelligence events (Architecture V2.1, Phase 4A).
            "RepositoryParsed", "RepositoryMapped", "SymbolIndexed",
            "ImpactAnalyzed", "RepositoryRanked",
            # Incremental Index Manager events (Architecture V2.1, Phase 4B).
            "RepositoryScanStarted", "RepositoryScanCompleted",
            "FilesChanged", "IncrementalRebuildStarted", "IncrementalRebuildCompleted",
            "CacheHit", "CacheMiss", "ManifestUpdated",
            # Reasoning loop events (Iterative Agent Loop evolution).
            "IterationCompleted",
            # Review Agent event.
            "ReviewAgentCompleted",
            # Verification Pipeline event.
            "VerificationPipelineCompleted",
            # Benchmark Framework events.
            "BenchmarkStarted", "BenchmarkModeCompleted", "BenchmarkCompleted",
            # Tool Orchestrator events (Architecture V2.1, Phase 5).
            "ToolRegistered", "ToolSelected", "ToolExecutionStarted",
            "ToolExecutionCompleted", "ToolExecutionFailed",
            "ToolRecovered", "ToolPolicyRejected",
        }
        actual = {e.value for e in EventType}
        assert actual == expected

    def test_serialization_roundtrip(self) -> None:
        event = Event(
            timestamp=1000.0,
            session_id="s1",
            tool_name="run_tests",
            event_type=EventType.TestRun,
            metadata={"passed": True},
        )
        data = event.model_dump()
        restored = Event(**data)
        assert restored == event

    def test_json_roundtrip(self) -> None:
        event = Event(
            timestamp=1000.0,
            session_id="s1",
            tool_name="review_code",
            event_type=EventType.ReviewRun,
            metadata={"score": 8},
        )
        json_str = event.model_dump_json()
        restored = Event.model_validate_json(json_str)
        assert restored == event


# ── EventBus tests ───────────────────────────────────────────────────────────


def _make_event(**overrides) -> Event:
    defaults = {
        "session_id": "test",
        "tool_name": "read_file",
        "event_type": EventType.FileRead,
    }
    return Event(**(defaults | overrides))


class TestEventBus:

    def test_subscribe_and_publish(self) -> None:
        bus = EventBus()
        received: list[Event] = []
        bus.subscribe(received.append)

        event = _make_event()
        bus.publish(event)

        assert received == [event]

    def test_multiple_subscribers(self) -> None:
        bus = EventBus()
        a: list[Event] = []
        b: list[Event] = []
        bus.subscribe(a.append)
        bus.subscribe(b.append)

        event = _make_event()
        bus.publish(event)

        assert a == [event]
        assert b == [event]

    def test_unsubscribe(self) -> None:
        bus = EventBus()
        received: list[Event] = []
        bus.subscribe(received.append)
        bus.unsubscribe(received.append)

        bus.publish(_make_event())

        assert received == []

    def test_publish_with_no_subscribers(self) -> None:
        bus = EventBus()
        bus.publish(_make_event())  # should not raise

    def test_ordering_preserved(self) -> None:
        bus = EventBus()
        received: list[Event] = []
        bus.subscribe(received.append)

        e1 = _make_event(tool_name="first")
        e2 = _make_event(tool_name="second")
        e3 = _make_event(tool_name="third")
        bus.publish(e1)
        bus.publish(e2)
        bus.publish(e3)

        assert received == [e1, e2, e3]

    def test_subscriber_receives_correct_event_data(self) -> None:
        bus = EventBus()
        received: list[Event] = []
        bus.subscribe(received.append)

        bus.publish(_make_event(
            tool_name="write_file",
            event_type=EventType.FileWrite,
            metadata={"file": "main.py", "reason": "bugfix"},
        ))

        assert len(received) == 1
        assert received[0].tool_name == "write_file"
        assert received[0].event_type == EventType.FileWrite
        assert received[0].metadata["reason"] == "bugfix"

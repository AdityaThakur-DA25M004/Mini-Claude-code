"""Phase 5 tests — incremental summaries, resume, and feature_progress."""

from __future__ import annotations

from agent.historian.events import Event, EventBus, EventType
from agent.historian.service import Historian, InMemoryStorage
from agent.historian.storage import SQLiteStorage


def _event(**overrides) -> Event:
    defaults = {
        "session_id": "s1",
        "tool_name": "read_file",
        "event_type": EventType.FileRead,
        "metadata": {},
    }
    return Event(**(defaults | overrides))


class TestIncrementalSummary:

    def test_summary_generated_after_n_events(self) -> None:
        storage = InMemoryStorage()
        historian = Historian(storage=storage, summary_interval=5)
        bus = EventBus()
        historian.subscribe(bus)

        for i in range(5):
            bus.publish(_event(timestamp=float(i)))

        summaries = storage.get_summaries(session_id="s1")
        assert len(summaries) == 1
        assert "5 events" in summaries[0]["content"]

    def test_summary_generated_every_n_events(self) -> None:
        storage = InMemoryStorage()
        historian = Historian(storage=storage, summary_interval=3)
        bus = EventBus()
        historian.subscribe(bus)

        for i in range(9):
            bus.publish(_event(timestamp=float(i)))

        summaries = storage.get_summaries(session_id="s1")
        assert len(summaries) == 3

    def test_no_summary_before_interval(self) -> None:
        storage = InMemoryStorage()
        historian = Historian(storage=storage, summary_interval=10)
        bus = EventBus()
        historian.subscribe(bus)

        for i in range(9):
            bus.publish(_event(timestamp=float(i)))

        summaries = storage.get_summaries(session_id="s1")
        assert len(summaries) == 0

    def test_summary_includes_modified_files(self) -> None:
        storage = InMemoryStorage()
        historian = Historian(storage=storage, summary_interval=3)
        bus = EventBus()
        historian.subscribe(bus)

        bus.publish(_event(event_type=EventType.FileWrite,
                           metadata={"file": "auth.py"}))
        bus.publish(_event(event_type=EventType.FileWrite,
                           metadata={"file": "config.py"}))
        bus.publish(_event(event_type=EventType.FileRead))

        summaries = storage.get_summaries(session_id="s1")
        assert len(summaries) == 1
        assert "auth.py" in summaries[0]["content"]
        assert "config.py" in summaries[0]["content"]

    def test_summary_includes_test_stats(self) -> None:
        storage = InMemoryStorage()
        historian = Historian(storage=storage, summary_interval=3)
        bus = EventBus()
        historian.subscribe(bus)

        bus.publish(_event(event_type=EventType.TestRun,
                           tool_name="run_tests", metadata={"passed": True}))
        bus.publish(_event(event_type=EventType.TestRun,
                           tool_name="run_tests", metadata={"passed": False}))
        bus.publish(_event(event_type=EventType.FileRead))

        summaries = storage.get_summaries(session_id="s1")
        content = summaries[0]["content"]
        assert "1 passed" in content
        assert "1 failed" in content

    def test_summary_includes_search_count(self) -> None:
        storage = InMemoryStorage()
        historian = Historian(storage=storage, summary_interval=2)
        bus = EventBus()
        historian.subscribe(bus)

        bus.publish(_event(event_type=EventType.RepositorySearch,
                           tool_name="search_repository"))
        bus.publish(_event(event_type=EventType.RepositorySearch,
                           tool_name="search_repository"))

        summaries = storage.get_summaries(session_id="s1")
        assert "searches: 2" in summaries[0]["content"].lower()


class TestGetSummary:

    def test_returns_existing_summary(self) -> None:
        storage = InMemoryStorage()
        historian = Historian(storage=storage, summary_interval=2)
        bus = EventBus()
        historian.subscribe(bus)

        bus.publish(_event())
        bus.publish(_event())

        result = historian.get_summary(session_id="s1")
        assert "2 events" in result

    def test_generates_on_demand_if_none_exists(self) -> None:
        storage = InMemoryStorage()
        historian = Historian(storage=storage, summary_interval=100)
        bus = EventBus()
        historian.subscribe(bus)

        bus.publish(_event())

        result = historian.get_summary(session_id="s1")
        assert "1 events" in result

    def test_no_events_returns_fallback(self) -> None:
        historian = Historian(storage=InMemoryStorage())
        result = historian.get_summary(session_id="empty")
        assert "No events recorded" in result


class TestResume:

    def test_resume_returns_all_fields(self) -> None:
        historian = Historian(storage=InMemoryStorage())
        bus = EventBus()
        historian.subscribe(bus)

        bus.publish(_event(event_type=EventType.FileWrite,
                           metadata={"file": "main.py"}))
        bus.publish(_event(event_type=EventType.TestRun,
                           tool_name="run_tests", metadata={"passed": False}))
        bus.publish(_event(event_type=EventType.Error,
                           metadata={"error": "syntax error"}))

        result = historian.resume("s1")
        assert result["session_id"] == "s1"
        assert "main.py" in result["modified_files"]
        assert len(result["open_issues"]) == 2  # failed test + error
        assert result["total_events"] == 3
        assert isinstance(result["recent_timeline"], list)
        assert isinstance(result["summary"], str)

    def test_resume_empty_session(self) -> None:
        historian = Historian(storage=InMemoryStorage())
        result = historian.resume("empty")
        assert result["total_events"] == 0
        assert result["modified_files"] == []


class TestFeatureProgress:

    def test_feature_progress_counts(self) -> None:
        historian = Historian(storage=InMemoryStorage())
        bus = EventBus()
        historian.subscribe(bus)

        bus.publish(_event(event_type=EventType.FileWrite,
                           metadata={"file": "a.py"}))
        bus.publish(_event(event_type=EventType.PatchApplied,
                           metadata={"file": "b.py"}))
        bus.publish(_event(event_type=EventType.TestRun,
                           metadata={"passed": True}))
        bus.publish(_event(event_type=EventType.TestRun,
                           metadata={"passed": False}))
        bus.publish(_event(event_type=EventType.RepositorySearch))
        bus.publish(_event(event_type=EventType.ReviewRun))
        bus.publish(_event(event_type=EventType.Error,
                           metadata={"error": "fail"}))

        progress = historian.feature_progress("s1")
        assert progress["total_events"] == 7
        assert sorted(progress["files_modified"]) == ["a.py", "b.py"]
        assert progress["tests_passed"] == 1
        assert progress["tests_failed"] == 1
        assert progress["searches"] == 1
        assert progress["reviews"] == 1
        assert progress["errors"] == 1


class TestSummaryWithSQLite:

    def test_incremental_summary_persists(self) -> None:
        storage = SQLiteStorage(":memory:")
        historian = Historian(storage=storage, summary_interval=3)
        bus = EventBus()
        historian.subscribe(bus)

        for _ in range(3):
            bus.publish(_event())

        summaries = storage.get_summaries(session_id="s1")
        assert len(summaries) == 1

    def test_resume_with_sqlite(self) -> None:
        storage = SQLiteStorage(":memory:")
        historian = Historian(storage=storage)
        bus = EventBus()
        historian.subscribe(bus)

        bus.publish(_event(event_type=EventType.FileWrite,
                           metadata={"file": "x.py"}))

        result = historian.resume("s1")
        assert "x.py" in result["modified_files"]

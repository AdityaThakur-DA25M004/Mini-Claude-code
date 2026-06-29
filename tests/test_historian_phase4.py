"""Phase 4 tests — SQLite storage for raw events and summaries."""

from __future__ import annotations

import time

import pytest

from agent.historian.events import Event, EventBus, EventType
from agent.historian.service import Historian
from agent.historian.storage import SQLiteStorage


def _event(**overrides) -> Event:
    defaults = {
        "session_id": "s1",
        "tool_name": "read_file",
        "event_type": EventType.FileRead,
        "metadata": {},
    }
    return Event(**(defaults | overrides))


class TestSQLiteStorageEvents:

    def test_store_and_retrieve(self) -> None:
        storage = SQLiteStorage(":memory:")
        event = _event(metadata={"path": "main.py"})
        storage.store_event(event)
        events = storage.get_events()
        assert len(events) == 1
        assert events[0].tool_name == "read_file"
        assert events[0].metadata["path"] == "main.py"

    def test_filter_by_session(self) -> None:
        storage = SQLiteStorage(":memory:")
        storage.store_event(_event(session_id="a"))
        storage.store_event(_event(session_id="b"))
        storage.store_event(_event(session_id="a"))
        assert len(storage.get_events(session_id="a")) == 2
        assert len(storage.get_events(session_id="b")) == 1

    def test_filter_by_event_type(self) -> None:
        storage = SQLiteStorage(":memory:")
        storage.store_event(_event(event_type=EventType.FileRead))
        storage.store_event(_event(event_type=EventType.TestRun))
        assert len(storage.get_events(event_type="FileRead")) == 1
        assert len(storage.get_events(event_type="TestRun")) == 1

    def test_filter_by_tool_name(self) -> None:
        storage = SQLiteStorage(":memory:")
        storage.store_event(_event(tool_name="read_file"))
        storage.store_event(_event(tool_name="run_tests"))
        assert len(storage.get_events(tool_name="read_file")) == 1

    def test_combined_filters(self) -> None:
        storage = SQLiteStorage(":memory:")
        storage.store_event(_event(session_id="a", event_type=EventType.FileRead))
        storage.store_event(_event(session_id="a", event_type=EventType.TestRun))
        storage.store_event(_event(session_id="b", event_type=EventType.FileRead))
        result = storage.get_events(session_id="a", event_type="FileRead")
        assert len(result) == 1

    def test_limit(self) -> None:
        storage = SQLiteStorage(":memory:")
        for i in range(10):
            storage.store_event(_event(timestamp=float(i)))
        assert len(storage.get_events(limit=3)) == 3

    def test_limit_returns_most_recent(self) -> None:
        storage = SQLiteStorage(":memory:")
        for i in range(10):
            storage.store_event(_event(timestamp=float(i), tool_name=f"t{i}"))
        events = storage.get_events(limit=3)
        assert events[0].tool_name == "t7"
        assert events[2].tool_name == "t9"

    def test_ordering_preserved(self) -> None:
        storage = SQLiteStorage(":memory:")
        storage.store_event(_event(timestamp=100.0, tool_name="first"))
        storage.store_event(_event(timestamp=200.0, tool_name="second"))
        events = storage.get_events()
        assert events[0].tool_name == "first"
        assert events[1].tool_name == "second"

    def test_metadata_roundtrip(self) -> None:
        storage = SQLiteStorage(":memory:")
        meta = {"file": "auth.py", "lines_added": 28, "reason": "JWT"}
        storage.store_event(_event(metadata=meta))
        events = storage.get_events()
        assert events[0].metadata == meta

    def test_event_type_roundtrip(self) -> None:
        storage = SQLiteStorage(":memory:")
        for et in EventType:
            storage.store_event(_event(event_type=et))
        events = storage.get_events(limit=100)
        types = {e.event_type for e in events}
        assert types == set(EventType)


class TestSQLiteStorageSummaries:

    def test_store_and_retrieve_summary(self) -> None:
        storage = SQLiteStorage(":memory:")
        storage.store_summary("s1", "Work completed on auth module", time.time(), 5)
        summaries = storage.get_summaries(session_id="s1")
        assert len(summaries) == 1
        assert "auth module" in summaries[0]["content"]
        assert summaries[0]["event_count"] == 5

    def test_filter_summaries_by_session(self) -> None:
        storage = SQLiteStorage(":memory:")
        storage.store_summary("s1", "Summary A", 100.0, 3)
        storage.store_summary("s2", "Summary B", 200.0, 5)
        assert len(storage.get_summaries(session_id="s1")) == 1
        assert len(storage.get_summaries(session_id="s2")) == 1

    def test_summary_limit(self) -> None:
        storage = SQLiteStorage(":memory:")
        for i in range(5):
            storage.store_summary("s1", f"Summary {i}", float(i), i)
        assert len(storage.get_summaries(limit=2)) == 2

    def test_all_summaries(self) -> None:
        storage = SQLiteStorage(":memory:")
        storage.store_summary("s1", "A", 100.0, 1)
        storage.store_summary("s2", "B", 200.0, 2)
        assert len(storage.get_summaries()) == 2


class TestSQLiteWithHistorian:

    def test_historian_uses_sqlite_backend(self) -> None:
        storage = SQLiteStorage(":memory:")
        historian = Historian(storage=storage)
        bus = EventBus()
        historian.subscribe(bus)

        bus.publish(_event(metadata={"path": "main.py"}))
        bus.publish(_event(tool_name="run_tests", event_type=EventType.TestRun))

        assert historian.event_count == 2
        events = historian.get_events()
        assert len(events) == 2
        assert events[0].metadata["path"] == "main.py"

    def test_why_changed_with_sqlite(self) -> None:
        storage = SQLiteStorage(":memory:")
        historian = Historian(storage=storage)
        bus = EventBus()
        historian.subscribe(bus)

        bus.publish(_event(
            event_type=EventType.FileWrite,
            metadata={"file": "auth.py", "reason": "Add JWT"},
        ))

        result = historian.why_changed("auth.py")
        assert "Add JWT" in result

    def test_timeline_with_sqlite(self) -> None:
        storage = SQLiteStorage(":memory:")
        historian = Historian(storage=storage)
        bus = EventBus()
        historian.subscribe(bus)

        bus.publish(_event(timestamp=100.0, event_type=EventType.RepositorySearch))
        bus.publish(_event(timestamp=200.0, event_type=EventType.PatchApplied))

        tl = historian.timeline()
        assert len(tl) == 2
        assert tl[0]["timestamp"] == 100.0

    def test_file_based_sqlite(self, tmp_path) -> None:
        db_path = tmp_path / "historian.db"
        storage = SQLiteStorage(db_path)
        storage.store_event(_event(metadata={"test": True}))
        storage.close()

        storage2 = SQLiteStorage(db_path)
        events = storage2.get_events()
        assert len(events) == 1
        assert events[0].metadata["test"] is True
        storage2.close()

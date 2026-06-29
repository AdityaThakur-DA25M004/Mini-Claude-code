"""Phase 3 tests — Historian service (subscriber, facts-only recording)."""

from __future__ import annotations

import pytest

from agent.historian.events import Event, EventBus, EventType
from agent.historian.service import Historian, InMemoryStorage


def _event(**overrides) -> Event:
    defaults = {
        "session_id": "s1",
        "tool_name": "read_file",
        "event_type": EventType.FileRead,
        "metadata": {},
    }
    return Event(**(defaults | overrides))


class TestHistorianSubscription:

    def test_subscribe_records_events(self) -> None:
        bus = EventBus()
        historian = Historian()
        historian.subscribe(bus)

        bus.publish(_event())
        bus.publish(_event(tool_name="run_tests", event_type=EventType.TestRun))

        assert historian.event_count == 2

    def test_events_stored_in_order(self) -> None:
        bus = EventBus()
        historian = Historian()
        historian.subscribe(bus)

        bus.publish(_event(timestamp=100.0, tool_name="first"))
        bus.publish(_event(timestamp=200.0, tool_name="second"))

        events = historian.get_events()
        assert len(events) == 2
        assert events[0].tool_name == "first"
        assert events[1].tool_name == "second"


class TestHistorianGetEvents:

    def test_filter_by_session_id(self) -> None:
        historian = Historian()
        bus = EventBus()
        historian.subscribe(bus)

        bus.publish(_event(session_id="a"))
        bus.publish(_event(session_id="b"))
        bus.publish(_event(session_id="a"))

        assert len(historian.get_events(session_id="a")) == 2
        assert len(historian.get_events(session_id="b")) == 1

    def test_filter_by_event_type(self) -> None:
        historian = Historian()
        bus = EventBus()
        historian.subscribe(bus)

        bus.publish(_event(event_type=EventType.FileRead))
        bus.publish(_event(event_type=EventType.TestRun))
        bus.publish(_event(event_type=EventType.FileRead))

        assert len(historian.get_events(event_type="FileRead")) == 2
        assert len(historian.get_events(event_type="TestRun")) == 1

    def test_filter_by_tool_name(self) -> None:
        historian = Historian()
        bus = EventBus()
        historian.subscribe(bus)

        bus.publish(_event(tool_name="read_file"))
        bus.publish(_event(tool_name="run_tests"))

        assert len(historian.get_events(tool_name="read_file")) == 1

    def test_limit(self) -> None:
        historian = Historian()
        bus = EventBus()
        historian.subscribe(bus)

        for i in range(10):
            bus.publish(_event(tool_name=f"tool_{i}"))

        assert len(historian.get_events(limit=3)) == 3


class TestWhyChanged:

    def test_returns_reason_when_present(self) -> None:
        historian = Historian()
        bus = EventBus()
        historian.subscribe(bus)

        bus.publish(_event(
            event_type=EventType.FileWrite,
            tool_name="write_file",
            metadata={"file": "auth.py", "reason": "Implement JWT validation"},
        ))

        result = historian.why_changed("auth.py")
        assert "Implement JWT validation" in result

    def test_returns_no_reason_when_absent(self) -> None:
        historian = Historian()
        bus = EventBus()
        historian.subscribe(bus)

        bus.publish(_event(
            event_type=EventType.FileWrite,
            tool_name="write_file",
            metadata={"file": "auth.py"},
        ))

        result = historian.why_changed("auth.py")
        assert "No reason was recorded" in result

    def test_never_fabricates_reason(self) -> None:
        """If no reason was given, the Historian must NOT invent one."""
        historian = Historian()
        bus = EventBus()
        historian.subscribe(bus)

        bus.publish(_event(
            event_type=EventType.FileWrite,
            metadata={"file": "config.py", "lines_added": 5},
        ))

        result = historian.why_changed("config.py")
        assert "No reason was recorded" in result

    def test_multiple_reasons_for_same_file(self) -> None:
        historian = Historian()
        bus = EventBus()
        historian.subscribe(bus)

        bus.publish(_event(
            event_type=EventType.FileWrite,
            metadata={"file": "auth.py", "reason": "Add login"},
        ))
        bus.publish(_event(
            event_type=EventType.PatchApplied,
            metadata={"file": "auth.py", "reason": "Fix logout"},
        ))

        result = historian.why_changed("auth.py")
        assert "Add login" in result
        assert "Fix logout" in result

    def test_scoped_to_session(self) -> None:
        historian = Historian()
        bus = EventBus()
        historian.subscribe(bus)

        bus.publish(_event(
            session_id="s1",
            event_type=EventType.FileWrite,
            metadata={"file": "auth.py", "reason": "session 1 change"},
        ))
        bus.publish(_event(
            session_id="s2",
            event_type=EventType.FileWrite,
            metadata={"file": "auth.py", "reason": "session 2 change"},
        ))

        result = historian.why_changed("auth.py", session_id="s1")
        assert "session 1 change" in result
        assert "session 2 change" not in result


class TestTimeline:

    def test_timeline_returns_ordered_entries(self) -> None:
        historian = Historian()
        bus = EventBus()
        historian.subscribe(bus)

        bus.publish(_event(timestamp=100.0, tool_name="search_repository",
                           event_type=EventType.RepositorySearch))
        bus.publish(_event(timestamp=200.0, tool_name="apply_patch",
                           event_type=EventType.PatchApplied))
        bus.publish(_event(timestamp=300.0, tool_name="run_tests",
                           event_type=EventType.TestRun))

        tl = historian.timeline()
        assert len(tl) == 3
        assert tl[0]["timestamp"] == 100.0
        assert tl[1]["event_type"] == "PatchApplied"
        assert tl[2]["tool_name"] == "run_tests"

    def test_timeline_limit(self) -> None:
        historian = Historian()
        bus = EventBus()
        historian.subscribe(bus)

        for i in range(10):
            bus.publish(_event(timestamp=float(i)))

        assert len(historian.timeline(limit=5)) == 5


class TestInMemoryStorage:

    def test_stores_and_retrieves(self) -> None:
        storage = InMemoryStorage()
        event = _event()
        storage.store_event(event)
        assert storage.get_events() == [event]

    def test_combined_filters(self) -> None:
        storage = InMemoryStorage()
        storage.store_event(_event(session_id="a", event_type=EventType.FileRead))
        storage.store_event(_event(session_id="a", event_type=EventType.TestRun))
        storage.store_event(_event(session_id="b", event_type=EventType.FileRead))

        result = storage.get_events(session_id="a", event_type="FileRead")
        assert len(result) == 1


class TestHistorianNeverCallsTools:
    """The Historian must be a pure observer — verify it has no tool access."""

    def test_historian_has_no_tool_methods(self) -> None:
        historian = Historian()
        for forbidden in ("write_and_test", "run_tests", "generate_code",
                          "apply_patch", "write_file", "read_file"):
            assert not hasattr(historian, forbidden), (
                f"Historian must not have method '{forbidden}'"
            )

"""Phase 6 tests — Historian exposed as MCP tools.

Tests verify: (1) the Historian instance wiring works, (2) all 5 MCP tool
functions exist and return correct data, (3) deferred tools are not present.
"""

from __future__ import annotations

import json
from unittest.mock import patch

import pytest

from agent.historian.bus import get_event_bus, reset_event_bus
from agent.historian.context import set_session_id
from agent.historian.events import Event, EventBus, EventType
from agent.historian.instance import get_historian, reset_historian
from agent.historian.service import Historian, InMemoryStorage


@pytest.fixture(autouse=True)
def _fresh_state():
    reset_event_bus()
    reset_historian()
    set_session_id("test-session")
    yield
    reset_event_bus()
    reset_historian()


def _event(**overrides) -> Event:
    defaults = {
        "session_id": "test-session",
        "tool_name": "read_file",
        "event_type": EventType.FileRead,
        "metadata": {},
    }
    return Event(**(defaults | overrides))


class TestHistorianInstance:

    def test_get_historian_returns_same_instance(self, tmp_path) -> None:
        db = tmp_path / "test.db"
        h1 = get_historian(db_path=db)
        h2 = get_historian(db_path=db)
        assert h1 is h2

    def test_historian_is_subscribed_to_bus(self, tmp_path) -> None:
        db = tmp_path / "test.db"
        historian = get_historian(db_path=db)
        bus = get_event_bus()
        bus.publish(_event())
        assert historian.event_count == 1


class TestMCPToolSummary:

    def test_summary_returns_string(self, tmp_path) -> None:
        db = tmp_path / "test.db"
        historian = get_historian(db_path=db)
        bus = get_event_bus()

        bus.publish(_event(event_type=EventType.FileWrite,
                           metadata={"file": "main.py"}))

        result = historian.get_summary(session_id="test-session")
        assert isinstance(result, str)
        assert "main.py" in result


class TestMCPToolTimeline:

    def test_timeline_returns_ordered_entries(self, tmp_path) -> None:
        db = tmp_path / "test.db"
        historian = get_historian(db_path=db)
        bus = get_event_bus()

        bus.publish(_event(timestamp=100.0, event_type=EventType.RepositorySearch))
        bus.publish(_event(timestamp=200.0, event_type=EventType.PatchApplied))

        tl = historian.timeline(session_id="test-session")
        assert len(tl) == 2
        assert tl[0]["timestamp"] == 100.0
        assert tl[1]["event_type"] == "PatchApplied"


class TestMCPToolWhyChanged:

    def test_why_changed_with_reason(self, tmp_path) -> None:
        db = tmp_path / "test.db"
        historian = get_historian(db_path=db)
        bus = get_event_bus()

        bus.publish(_event(
            event_type=EventType.FileWrite,
            metadata={"file": "auth.py", "reason": "Add JWT validation"},
        ))

        result = historian.why_changed("auth.py", session_id="test-session")
        assert "Add JWT validation" in result

    def test_why_changed_without_reason(self, tmp_path) -> None:
        db = tmp_path / "test.db"
        historian = get_historian(db_path=db)
        bus = get_event_bus()

        bus.publish(_event(
            event_type=EventType.FileWrite,
            metadata={"file": "auth.py"},
        ))

        result = historian.why_changed("auth.py", session_id="test-session")
        assert "No reason was recorded" in result


class TestMCPToolResume:

    def test_resume_returns_complete_packet(self, tmp_path) -> None:
        db = tmp_path / "test.db"
        historian = get_historian(db_path=db)
        bus = get_event_bus()

        bus.publish(_event(event_type=EventType.FileWrite,
                           metadata={"file": "main.py"}))
        bus.publish(_event(event_type=EventType.TestRun,
                           tool_name="run_tests",
                           metadata={"passed": False}))

        result = historian.resume("test-session")
        assert result["session_id"] == "test-session"
        assert "main.py" in result["modified_files"]
        assert len(result["open_issues"]) >= 1
        assert result["total_events"] == 2


class TestMCPToolFeatureProgress:

    def test_feature_progress_counts(self, tmp_path) -> None:
        db = tmp_path / "test.db"
        historian = get_historian(db_path=db)
        bus = get_event_bus()

        bus.publish(_event(event_type=EventType.FileWrite,
                           metadata={"file": "a.py"}))
        bus.publish(_event(event_type=EventType.TestRun,
                           metadata={"passed": True}))
        bus.publish(_event(event_type=EventType.RepositorySearch))

        progress = historian.feature_progress("test-session")
        assert progress["files_modified"] == ["a.py"]
        assert progress["tests_passed"] == 1
        assert progress["searches"] == 1


class TestAllFiveMCPToolsExist:
    """Verify that exactly the 5 specified Historian MCP tools are defined."""

    def test_mcp_server_defines_historian_tools(self) -> None:
        try:
            import mcp_server
        except SystemExit:
            pytest.skip("mcp package not installed")

        historian_tools = {"summary", "timeline", "why_changed", "resume",
                           "feature_progress"}
        for name in historian_tools:
            assert hasattr(mcp_server, name), (
                f"MCP tool '{name}' not found in mcp_server.py"
            )

    def test_deferred_tools_not_present(self) -> None:
        try:
            import mcp_server
        except SystemExit:
            pytest.skip("mcp package not installed")

        deferred = {"get_last_changes", "architecture_decisions"}
        for name in deferred:
            assert not hasattr(mcp_server, name), (
                f"Deferred tool '{name}' should not exist yet"
            )

"""Phase 7 tests — Historian UI integration.

Since Streamlit UI tests require a running server, these tests verify:
  1. The Historian tab is defined in app.py
  2. All 5 sub-tabs exist (Timeline, Summary, Why Changed, Resume, Progress)
  3. The import wiring works (get_historian is importable from the UI module)
  4. End-to-end: events emitted by capabilities flow through to the Historian
"""

from __future__ import annotations

from pathlib import Path

import pytest

from agent.historian.bus import get_event_bus, reset_event_bus
from agent.historian.context import set_session_id
from agent.historian.events import Event, EventType
from agent.historian.instance import get_historian, reset_historian


@pytest.fixture(autouse=True)
def _fresh():
    reset_event_bus()
    reset_historian()
    set_session_id("ui-test")
    yield
    reset_event_bus()
    reset_historian()


class TestUIDefinition:

    def test_historian_tab_in_app(self) -> None:
        # The Historian surface is now its own multipage page (ui/pages/8_Historian.py).
        page_path = Path(__file__).resolve().parent.parent / "ui" / "pages" / "8_Historian.py"
        source = page_path.read_text(encoding="utf-8")
        assert "Historian" in source

    def test_all_subtabs_defined(self) -> None:
        page_path = Path(__file__).resolve().parent.parent / "ui" / "pages" / "8_Historian.py"
        source = page_path.read_text(encoding="utf-8")
        for tab_name in ["Timeline", "Summary", "Why Changed", "Resume", "Progress"]:
            assert f'"{tab_name}"' in source, f"Sub-tab '{tab_name}' not found in Historian page"

    def test_get_historian_import(self) -> None:
        from agent.historian.instance import get_historian
        assert callable(get_historian)


class TestEndToEnd:

    def test_capability_events_reach_historian(self, tmp_path: Path) -> None:
        db = tmp_path / "e2e.db"
        historian = get_historian(db_path=db)
        bus = get_event_bus()

        set_session_id("e2e-session")

        # Simulate what capabilities.py does
        from agent.historian.events import Event, EventType
        bus.publish(Event(
            session_id="e2e-session",
            tool_name="read_file",
            event_type=EventType.FileRead,
            metadata={"path": "main.py", "size": 100},
        ))
        bus.publish(Event(
            session_id="e2e-session",
            tool_name="write_file",
            event_type=EventType.FileWrite,
            metadata={"file": "auth.py", "reason": "Add login"},
        ))
        bus.publish(Event(
            session_id="e2e-session",
            tool_name="run_tests",
            event_type=EventType.TestRun,
            metadata={"passed": True, "duration_s": 2.0},
        ))

        assert historian.event_count == 3

        tl = historian.timeline(session_id="e2e-session")
        assert len(tl) == 3

        why = historian.why_changed("auth.py", session_id="e2e-session")
        assert "Add login" in why

        resume = historian.resume("e2e-session")
        assert "auth.py" in resume["modified_files"]
        assert resume["total_events"] == 3

        progress = historian.feature_progress("e2e-session")
        assert progress["tests_passed"] == 1
        assert progress["files_modified"] == ["auth.py"]

    def test_summary_generated_after_interval(self, tmp_path: Path) -> None:
        from agent.historian.service import Historian
        from agent.historian.storage import SQLiteStorage

        reset_historian()
        db = tmp_path / "summary.db"
        storage = SQLiteStorage(db)
        # Create a historian with a small interval
        hist = Historian(storage=storage, summary_interval=3)
        bus = get_event_bus()
        hist.subscribe(bus)

        for i in range(3):
            bus.publish(Event(
                session_id="sum-test",
                tool_name="read_file",
                event_type=EventType.FileRead,
                metadata={"path": f"file{i}.py"},
            ))

        summaries = storage.get_summaries(session_id="sum-test")
        assert len(summaries) == 1
        assert "3 events" in summaries[0]["content"]

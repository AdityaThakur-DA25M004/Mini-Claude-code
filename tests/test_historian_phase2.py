"""Phase 2 tests — capabilities emit events to the EventBus."""

from __future__ import annotations

from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from agent.historian.bus import get_event_bus, reset_event_bus
from agent.historian.context import set_session_id
from agent.historian.events import Event, EventType


@pytest.fixture(autouse=True)
def _fresh_bus():
    """Give every test a clean bus and session."""
    reset_event_bus()
    set_session_id("test-session")
    yield
    reset_event_bus()


def _collect_events() -> list[Event]:
    """Subscribe a collector to the global bus and return its list."""
    events: list[Event] = []
    get_event_bus().subscribe(events.append)
    return events


# ── read_file ────────────────────────────────────────────────────────────────


class TestReadFileEvents:

    def test_successful_read_emits_file_read(self, tmp_path: Path) -> None:
        target = tmp_path / "owner__repo"
        target.mkdir()
        (target / "hello.py").write_text("print('hi')", encoding="utf-8")

        events = _collect_events()

        with patch("agent.capabilities._SOURCES_DIR", target.parent / "owner__repo"):
            # Need to patch the sources dir to point to our tmp structure
            pass

        # Directly test by setting up the source dir
        import agent.capabilities as cap
        original_sources = cap._SOURCES_DIR
        cap._SOURCES_DIR = tmp_path.resolve()
        try:
            result = cap.cap_read_repo_file("owner__repo/hello.py")
            assert "print('hi')" in result
            assert len(events) == 1
            assert events[0].event_type == EventType.FileRead
            assert events[0].tool_name == "read_file"
            assert events[0].session_id == "test-session"
            assert events[0].metadata["path"] == "owner__repo/hello.py"
        finally:
            cap._SOURCES_DIR = original_sources

    def test_missing_file_emits_error(self, tmp_path: Path) -> None:
        (tmp_path / "repo").mkdir()
        events = _collect_events()

        import agent.capabilities as cap
        original = cap._SOURCES_DIR
        cap._SOURCES_DIR = tmp_path.resolve()
        try:
            result = cap.cap_read_repo_file("repo/nope.py")
            assert "Error" in result
            assert len(events) == 1
            assert events[0].event_type == EventType.Error
            assert events[0].tool_name == "read_file"
        finally:
            cap._SOURCES_DIR = original


# ── write_and_test (write_file / apply_patch) ────────────────────────────────


class TestWriteAndTestEvents:

    def test_write_without_tests_emits_file_write(self, tmp_path: Path) -> None:
        ws_root = str(tmp_path)
        events = _collect_events()

        from agent.capabilities import cap_write_and_test

        mock_ws = MagicMock()
        mock_ws.apply.return_value = [str(tmp_path / "out.py")]
        mock_ws.clear_backups.return_value = None

        with patch("agent.workspace.patcher.Workspace", return_value=mock_ws):
            result = cap_write_and_test(ws_root, "out.py", "x=1", run_tests_after=False)

        assert result["tests_run"] is False
        assert len(events) == 1
        assert events[0].event_type == EventType.FileWrite
        assert events[0].tool_name == "write_file"
        assert events[0].metadata["file"] == "out.py"

    def test_write_with_tests_emits_patch_applied(self, tmp_path: Path) -> None:
        ws_root = str(tmp_path)
        events = _collect_events()

        mock_ws = MagicMock()
        mock_result = MagicMock()
        mock_result.passed = True
        mock_result.summary = "All tests passed"
        mock_result.stdout = "ok"
        mock_result.stderr = ""

        with (
            patch("agent.workspace.patcher.Workspace", return_value=mock_ws),
            patch("agent.workspace.test_runner.apply_patch_and_test",
                  return_value=(mock_result, ["out.py"], False)),
        ):
            from agent.capabilities import cap_write_and_test
            result = cap_write_and_test(ws_root, "out.py", "x=1", run_tests_after=True)

        assert result["passed"] is True
        assert len(events) == 1
        assert events[0].event_type == EventType.PatchApplied
        assert events[0].tool_name == "apply_patch"
        assert events[0].metadata["passed"] is True
        assert events[0].metadata["rolled_back"] is False


# ── run_tests ────────────────────────────────────────────────────────────────


class TestRunTestsEvents:

    def test_run_tests_emits_test_run(self) -> None:
        events = _collect_events()

        mock_result = MagicMock()
        mock_result.passed = True
        mock_result.exit_code = 0
        mock_result.duration_s = 1.5
        mock_result.timed_out = False
        mock_result.stdout = "all passed"
        mock_result.stderr = ""

        with patch("agent.workspace.test_runner.run_tests", return_value=mock_result):
            from agent.capabilities import cap_run_tests
            result = cap_run_tests("/workspace", "tests/")

        assert result["passed"] is True
        assert len(events) == 1
        assert events[0].event_type == EventType.TestRun
        assert events[0].tool_name == "run_tests"
        assert events[0].metadata["passed"] is True
        assert events[0].metadata["duration_s"] == 1.5


# ── retrieve_context (search_repository) ─────────────────────────────────────


class TestRetrieveContextEvents:

    def test_search_emits_repository_search(self) -> None:
        events = _collect_events()

        mock_store = MagicMock()
        mock_chunk = MagicMock()
        mock_chunk.repo = "owner/repo"
        mock_chunk.file_path = "main.py"
        mock_chunk.start_line = 1
        mock_chunk.end_line = 10
        mock_chunk.chunk_type = "function"
        mock_chunk.text = "def hello(): pass"
        mock_store.search.return_value = [mock_chunk]

        with patch("agent.capabilities._get_store", return_value=mock_store):
            from agent.capabilities import cap_retrieve_context
            cap_retrieve_context("hello function", k=3)

        assert len(events) == 1
        assert events[0].event_type == EventType.RepositorySearch
        assert events[0].tool_name == "search_repository"
        assert events[0].metadata["query"] == "hello function"
        assert events[0].metadata["results"] == 1

    def test_search_no_results_still_emits(self) -> None:
        events = _collect_events()

        mock_store = MagicMock()
        mock_store.search.return_value = []

        with patch("agent.capabilities._get_store", return_value=mock_store):
            from agent.capabilities import cap_retrieve_context
            cap_retrieve_context("nonexistent")

        assert len(events) == 1
        assert events[0].event_type == EventType.RepositorySearch
        assert events[0].metadata["results"] == 0


# ── review_code ──────────────────────────────────────────────────────────────


class TestReviewCodeEvents:

    def test_review_emits_review_run(self) -> None:
        events = _collect_events()

        mock_review = MagicMock()
        mock_review.score = 9
        mock_review.risk = "low"
        mock_review.summary = "Good code"
        mock_review.issues = []

        mock_reviewer = MagicMock()
        mock_reviewer.review.return_value = mock_review
        mock_reviewer.last_cost = 0.01

        with patch("review.reviewer.Reviewer", return_value=mock_reviewer):
            from agent.capabilities import cap_review_code
            result = cap_review_code("def add(a, b): return a + b")

        assert result["score"] == 9
        assert len(events) == 1
        assert events[0].event_type == EventType.ReviewRun
        assert events[0].tool_name == "review_code"
        assert events[0].metadata["score"] == 9
        assert events[0].metadata["issues_count"] == 0


# ── session_id propagation ───────────────────────────────────────────────────


class TestSessionIdPropagation:

    def test_events_carry_session_id(self, tmp_path: Path) -> None:
        set_session_id("my-unique-session")
        events = _collect_events()

        (tmp_path / "r").mkdir()
        (tmp_path / "r" / "f.py").write_text("x=1", encoding="utf-8")

        import agent.capabilities as cap
        original = cap._SOURCES_DIR
        cap._SOURCES_DIR = tmp_path.resolve()
        try:
            cap.cap_read_repo_file("r/f.py")
        finally:
            cap._SOURCES_DIR = original

        assert events[0].session_id == "my-unique-session"


# ── _emit never crashes the tool ─────────────────────────────────────────────


class TestEmitSafety:

    def test_broken_subscriber_does_not_crash_tool(self, tmp_path: Path) -> None:
        def exploding_subscriber(event: Event) -> None:
            raise RuntimeError("boom")

        get_event_bus().subscribe(exploding_subscriber)

        (tmp_path / "r").mkdir()
        (tmp_path / "r" / "f.py").write_text("ok", encoding="utf-8")

        import agent.capabilities as cap
        original = cap._SOURCES_DIR
        cap._SOURCES_DIR = tmp_path.resolve()
        try:
            result = cap.cap_read_repo_file("r/f.py")
            assert result == "ok"
        finally:
            cap._SOURCES_DIR = original

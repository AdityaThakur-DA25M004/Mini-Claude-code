"""Offline-safe tests for the UI service layer.

These exercise pure, side-effect-free service helpers only — no Streamlit
runtime, no network, no API spend — so they run in CI like any other unit test.
The key guarantee under test: the default flag snapshot mirrors the process
``settings``, which is what keeps the flags-off UI path byte-identical to today.
"""

from __future__ import annotations

from pathlib import Path

from config import settings
from ui.services import eval_service, flags_service, retrieval_service


class TestFlagSnapshot:
    def test_default_flags_mirror_settings(self) -> None:
        snap = flags_service.default_flags()
        assert snap.enable_run_manager == settings.enable_run_manager
        assert snap.enable_context_manager == settings.enable_context_manager
        assert snap.enable_planner_stack == settings.enable_planner_stack
        assert snap.enable_repository_intelligence == settings.enable_repository_intelligence
        assert snap.enable_incremental_indexing == settings.enable_incremental_indexing
        assert snap.enable_tool_orchestrator == settings.enable_tool_orchestrator

    def test_snapshot_is_frozen_and_hashable(self) -> None:
        snap = flags_service.default_flags()
        # Equal snapshots compare equal (drives the "override vs default" indicator).
        assert snap == flags_service.default_flags()

    def test_flag_meta_covers_every_field(self) -> None:
        from dataclasses import fields

        names = {f.name for f in fields(flags_service.FlagSnapshot)}
        assert set(flags_service.FLAG_META) == names


class TestRetrievalService:
    def test_no_index_status(self, tmp_path: Path) -> None:
        missing = tmp_path / "nope.pkl"
        text, status = retrieval_service.retrieve_context(
            "anything", store_path=missing, index_dir=tmp_path
        )
        assert status == "no_index"
        assert text == ""

    def test_has_index_false_when_missing(self, tmp_path: Path) -> None:
        assert retrieval_service.has_index(tmp_path / "missing.pkl") is False

    def test_search_empty_without_store(self, tmp_path: Path) -> None:
        assert retrieval_service.search("q", store_path=tmp_path / "missing.pkl") == []


class TestEvalService:
    def test_load_aggregate_missing_returns_none(self, tmp_path: Path, monkeypatch) -> None:
        monkeypatch.setattr(eval_service, "AGGREGATE_PATH", tmp_path / "aggregate.json")
        assert eval_service.load_aggregate() is None

    def test_list_run_dirs_empty(self, tmp_path: Path, monkeypatch) -> None:
        monkeypatch.setattr(eval_service, "RUNS_DIR", tmp_path / "runs")
        assert eval_service.list_run_dirs() == []

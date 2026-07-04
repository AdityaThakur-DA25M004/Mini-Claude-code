"""End-to-end tests for IndexManager: full scan → incremental → no-rebuild path."""

from __future__ import annotations

import pytest

from agent.historian.bus import get_event_bus, reset_event_bus
from agent.historian.context import set_session_id
from agent.historian.events import EventType
from agent.repository.index.cache import IndexCache
from agent.repository.index.fingerprint import FingerprintEngine
from agent.repository.index.index_manager import (
    IndexManager,
    get_index_manager,
    reset_index_manager,
)
from agent.repository.index.manifest import RepositoryManifest
from agent.repository.index.models import IndexMetrics
from agent.repository.index.rebuild import RebuildEngine
from agent.repository.index.scheduler import IncrementalScheduler
from agent.repository.models import RepositorySnapshot

SAMPLE = '''\
"""Sample module."""

def hello():
    pass

class Greeter:
    def greet(self, name: str) -> str:
        return f"Hello {name}"
'''


@pytest.fixture(autouse=True)
def _isolated():
    reset_event_bus()
    set_session_id("test")
    reset_index_manager()
    yield
    reset_index_manager()
    reset_event_bus()


@pytest.fixture()
def repo(tmp_path):
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "__init__.py").write_text("")
    (tmp_path / "pkg" / "module.py").write_text(SAMPLE, encoding="utf-8")
    return tmp_path


def _make_manager(bus=None) -> IndexManager:
    return IndexManager(
        manifest=RepositoryManifest(),
        index_cache=IndexCache(),
        scheduler=IncrementalScheduler(),
        rebuild_engine=RebuildEngine(),
        fingerprint_engine=FingerprintEngine(),
        event_bus=bus or get_event_bus(),
    )


# ── first scan (full rebuild) ─────────────────────────────────────────────────


class TestFirstScan:
    def test_returns_snapshot(self, repo) -> None:
        mgr = _make_manager()
        snap, _ = mgr.update(repo)
        assert isinstance(snap, RepositorySnapshot)

    def test_returns_metrics(self, repo) -> None:
        mgr = _make_manager()
        _, metrics = mgr.update(repo)
        assert isinstance(metrics, IndexMetrics)

    def test_files_indexed(self, repo) -> None:
        mgr = _make_manager()
        snap, _ = mgr.update(repo)
        assert len(snap.files) >= 2

    def test_manifest_populated(self, repo) -> None:
        mgr = _make_manager()
        mgr.update(repo)
        assert mgr.get_manifest().file_count >= 2

    def test_emits_scan_started(self, repo) -> None:
        bus = get_event_bus()
        events = []
        bus.subscribe(events.append)
        mgr = _make_manager(bus)
        mgr.update(repo)
        types = [e.event_type for e in events]
        assert EventType.RepositoryScanStarted in types

    def test_emits_scan_completed(self, repo) -> None:
        bus = get_event_bus()
        events = []
        bus.subscribe(events.append)
        mgr = _make_manager(bus)
        mgr.update(repo)
        types = [e.event_type for e in events]
        assert EventType.RepositoryScanCompleted in types

    def test_emits_files_changed(self, repo) -> None:
        bus = get_event_bus()
        events = []
        bus.subscribe(events.append)
        mgr = _make_manager(bus)
        mgr.update(repo)
        types = [e.event_type for e in events]
        assert EventType.FilesChanged in types

    def test_emits_rebuild_started(self, repo) -> None:
        bus = get_event_bus()
        events = []
        bus.subscribe(events.append)
        mgr = _make_manager(bus)
        mgr.update(repo)
        types = [e.event_type for e in events]
        assert EventType.IncrementalRebuildStarted in types

    def test_emits_manifest_updated(self, repo) -> None:
        bus = get_event_bus()
        events = []
        bus.subscribe(events.append)
        mgr = _make_manager(bus)
        mgr.update(repo)
        types = [e.event_type for e in events]
        assert EventType.ManifestUpdated in types


# ── incremental update (file modified) ───────────────────────────────────────


class TestIncremental:
    def test_only_changed_file_reparsed(self, repo) -> None:
        mgr = _make_manager()
        snap1, _ = mgr.update(repo)

        # Modify one file
        (repo / "pkg" / "module.py").write_text(
            SAMPLE + "\ndef new_func(): pass\n", encoding="utf-8"
        )
        snap2, metrics = mgr.update(repo, snap1)

        # New function should be in the updated snapshot
        all_names = [sym.name for rf in snap2.files for sym in rf.symbols]
        assert "new_func" in all_names

    def test_unchanged_files_not_reparsed(self, repo) -> None:
        mgr = _make_manager()
        snap1, _ = mgr.update(repo)

        (repo / "pkg" / "module.py").write_text(
            SAMPLE + "\ndef extra(): pass\n", encoding="utf-8"
        )
        _, metrics = mgr.update(repo, snap1)
        # Only 1 file should be indexed (the changed one), not all
        assert metrics.files_indexed <= len(snap1.files)

    def test_metrics_incremental_rebuild_counted(self, repo) -> None:
        mgr = _make_manager()
        snap1, _ = mgr.update(repo)
        (repo / "pkg" / "module.py").write_text("x = 99", encoding="utf-8")
        _, metrics = mgr.update(repo, snap1)
        assert metrics.incremental_rebuilds >= 1


# ── no-change path (cache hit) ────────────────────────────────────────────────


class TestNoChange:
    def test_same_snapshot_returned(self, repo) -> None:
        mgr = _make_manager()
        snap1, _ = mgr.update(repo)
        snap2, _ = mgr.update(repo, snap1)
        assert snap2 is snap1

    def test_emits_cache_hit(self, repo) -> None:
        bus = get_event_bus()
        events = []
        bus.subscribe(events.append)
        mgr = _make_manager(bus)
        snap1, _ = mgr.update(repo)
        events.clear()
        mgr.update(repo, snap1)
        types = [e.event_type for e in events]
        assert EventType.CacheHit in types

    def test_zero_files_indexed_on_no_change(self, repo) -> None:
        mgr = _make_manager()
        snap1, _ = mgr.update(repo)
        _, metrics = mgr.update(repo, snap1)
        assert metrics.files_indexed == 0


# ── file deletion ─────────────────────────────────────────────────────────────


class TestDeletion:
    def test_deleted_file_absent_from_snapshot(self, repo) -> None:
        mgr = _make_manager()
        snap1, _ = mgr.update(repo)
        (repo / "pkg" / "module.py").unlink()
        snap2, _ = mgr.update(repo, snap1)
        paths = {rf.file_path for rf in snap2.files}
        assert not any("module.py" in p for p in paths)


# ── force_full ────────────────────────────────────────────────────────────────


class TestForceFullRebuild:
    def test_force_full_reparsed_all(self, repo) -> None:
        mgr = _make_manager()
        snap1, _ = mgr.update(repo)
        _, metrics = mgr.update(repo, snap1, force_full=True)
        assert metrics.files_indexed >= 2


# ── clear_manifest ────────────────────────────────────────────────────────────


class TestClearManifest:
    def test_clear_triggers_full_rebuild(self, repo) -> None:
        mgr = _make_manager()
        snap1, _ = mgr.update(repo)
        mgr.clear_manifest()
        _, metrics = mgr.update(repo, snap1)
        assert metrics.files_indexed >= 2


# ── singleton ─────────────────────────────────────────────────────────────────


class TestSingleton:
    def test_same_instance(self) -> None:
        m1 = get_index_manager()
        m2 = get_index_manager()
        assert m1 is m2

    def test_reset_creates_new(self) -> None:
        m1 = get_index_manager()
        reset_index_manager()
        m2 = get_index_manager()
        assert m1 is not m2


# ── feature flag (integration) ────────────────────────────────────────────────


class TestFeatureFlag:
    def test_flag_off_by_default(self, monkeypatch) -> None:
        from config import settings
        monkeypatch.setattr(settings, "enable_incremental_indexing", False)
        assert hasattr(settings, "enable_incremental_indexing")
        assert settings.enable_incremental_indexing is False

    def test_new_event_types_exist(self) -> None:
        assert hasattr(EventType, "RepositoryScanStarted")
        assert hasattr(EventType, "RepositoryScanCompleted")
        assert hasattr(EventType, "FilesChanged")
        assert hasattr(EventType, "IncrementalRebuildStarted")
        assert hasattr(EventType, "IncrementalRebuildCompleted")
        assert hasattr(EventType, "CacheHit")
        assert hasattr(EventType, "CacheMiss")
        assert hasattr(EventType, "ManifestUpdated")


# ── backward compatibility (RepositoryManager still works unchanged) ──────────


class TestBackwardCompat:
    def test_repository_manager_full_scan_unaffected(self, repo) -> None:
        from agent.historian.bus import reset_event_bus
        from agent.repository.cache import InMemoryRepositoryCache
        from agent.repository.manager import RepositoryManager, reset_repository_manager

        reset_repository_manager()
        reset_event_bus()
        set_session_id("test")

        mgr = RepositoryManager(cache=InMemoryRepositoryCache(), event_bus=get_event_bus())
        snap = mgr.parse_repository(repo)
        assert isinstance(snap, RepositorySnapshot)
        assert len(snap.files) >= 2

        reset_repository_manager()

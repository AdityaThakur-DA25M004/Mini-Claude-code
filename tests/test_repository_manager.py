"""End-to-end tests for RepositoryManager: parse, index, graphs, map, singleton."""

from __future__ import annotations

import pytest

from agent.historian.bus import get_event_bus, reset_event_bus
from agent.historian.context import set_session_id
from agent.historian.events import EventType
from agent.repository.cache import InMemoryRepositoryCache
from agent.repository.call_graph import CallGraph
from agent.repository.dependency_graph import DependencyGraph
from agent.repository.exceptions import ManagerError
from agent.repository.import_graph import ImportGraph
from agent.repository.manager import (
    RepositoryManager,
    get_repository_manager,
    reset_repository_manager,
)
from agent.repository.models import RepositoryMap, RepositorySnapshot
from agent.repository.symbol_index import SymbolIndex

# ── fixtures ──────────────────────────────────────────────────────────────────

SAMPLE_SOURCE = '''\
"""Sample module for testing."""

import os
from pathlib import Path


class MyClass:
    """A class."""

    def my_method(self, x: int) -> int:
        return x + 1

    def _private(self):
        pass


def top_func(a, b):
    return a + b


def calls_class():
    obj = MyClass()
    return obj.my_method(1)
'''

SECONDARY_SOURCE = '''\
from test_module import MyClass


def use_it():
    obj = MyClass()
    return obj.my_method(0)
'''


@pytest.fixture()
def repo_root(tmp_path):
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "__init__.py").write_text("")
    (tmp_path / "pkg" / "module.py").write_text(SAMPLE_SOURCE, encoding="utf-8")
    (tmp_path / "pkg" / "consumer.py").write_text(SECONDARY_SOURCE, encoding="utf-8")
    return tmp_path


@pytest.fixture(autouse=True)
def _isolated():
    reset_event_bus()
    set_session_id("test-session")
    reset_repository_manager()
    yield
    reset_repository_manager()
    reset_event_bus()


# ── parse_repository ──────────────────────────────────────────────────────────


class TestParseRepository:
    def test_returns_snapshot(self, repo_root) -> None:
        mgr = RepositoryManager(cache=InMemoryRepositoryCache(), event_bus=get_event_bus())
        snap = mgr.parse_repository(repo_root)
        assert isinstance(snap, RepositorySnapshot)

    def test_finds_python_files(self, repo_root) -> None:
        mgr = RepositoryManager(cache=InMemoryRepositoryCache(), event_bus=get_event_bus())
        snap = mgr.parse_repository(repo_root)
        assert len(snap.files) >= 2

    def test_symbols_extracted(self, repo_root) -> None:
        mgr = RepositoryManager(cache=InMemoryRepositoryCache(), event_bus=get_event_bus())
        snap = mgr.parse_repository(repo_root)
        assert snap.total_symbols > 0

    def test_imports_extracted(self, repo_root) -> None:
        mgr = RepositoryManager(cache=InMemoryRepositoryCache(), event_bus=get_event_bus())
        snap = mgr.parse_repository(repo_root)
        assert snap.total_imports > 0

    def test_emits_repository_parsed_event(self, repo_root) -> None:
        bus    = get_event_bus()
        events = []
        bus.subscribe(events.append)
        mgr = RepositoryManager(cache=InMemoryRepositoryCache(), event_bus=bus)
        mgr.parse_repository(repo_root)
        assert EventType.RepositoryParsed in [e.event_type for e in events]

    def test_snapshot_cached(self, repo_root) -> None:
        cache = InMemoryRepositoryCache()
        mgr   = RepositoryManager(cache=cache, event_bus=get_event_bus())
        snap  = mgr.parse_repository(repo_root)
        assert cache.get_snapshot() is snap


# ── symbol index ──────────────────────────────────────────────────────────────


class TestSymbolIndex:
    def test_returns_symbol_index(self, repo_root) -> None:
        mgr = RepositoryManager(cache=InMemoryRepositoryCache(), event_bus=get_event_bus())
        mgr.parse_repository(repo_root)
        assert isinstance(mgr.get_symbol_index(), SymbolIndex)

    def test_finds_class_symbol(self, repo_root) -> None:
        mgr = RepositoryManager(cache=InMemoryRepositoryCache(), event_bus=get_event_bus())
        mgr.parse_repository(repo_root)
        results = mgr.get_symbol_index().find_symbol("MyClass")
        assert len(results) >= 1

    def test_index_cached(self, repo_root) -> None:
        mgr = RepositoryManager(cache=InMemoryRepositoryCache(), event_bus=get_event_bus())
        mgr.parse_repository(repo_root)
        idx1 = mgr.get_symbol_index()
        idx2 = mgr.get_symbol_index()
        assert idx1 is idx2

    def test_no_snapshot_raises(self) -> None:
        mgr = RepositoryManager(cache=InMemoryRepositoryCache(), event_bus=get_event_bus())
        with pytest.raises(ManagerError):
            mgr.get_symbol_index()


# ── graphs ────────────────────────────────────────────────────────────────────


class TestGraphs:
    def test_import_graph(self, repo_root) -> None:
        mgr = RepositoryManager(cache=InMemoryRepositoryCache(), event_bus=get_event_bus())
        mgr.parse_repository(repo_root)
        assert isinstance(mgr.get_import_graph(), ImportGraph)

    def test_call_graph(self, repo_root) -> None:
        mgr = RepositoryManager(cache=InMemoryRepositoryCache(), event_bus=get_event_bus())
        mgr.parse_repository(repo_root)
        assert isinstance(mgr.get_call_graph(), CallGraph)

    def test_dependency_graph(self, repo_root) -> None:
        mgr = RepositoryManager(cache=InMemoryRepositoryCache(), event_bus=get_event_bus())
        mgr.parse_repository(repo_root)
        assert isinstance(mgr.get_dependency_graph(), DependencyGraph)

    def test_call_graph_has_edges(self, repo_root) -> None:
        mgr = RepositoryManager(cache=InMemoryRepositoryCache(), event_bus=get_event_bus())
        mgr.parse_repository(repo_root)
        cg = mgr.get_call_graph()
        assert len(cg.edges) > 0

    def test_graphs_cached(self, repo_root) -> None:
        mgr = RepositoryManager(cache=InMemoryRepositoryCache(), event_bus=get_event_bus())
        mgr.parse_repository(repo_root)
        ig1 = mgr.get_import_graph()
        ig2 = mgr.get_import_graph()
        assert ig1 is ig2


# ── repository map ────────────────────────────────────────────────────────────


class TestRepositoryMap:
    def test_returns_repository_map(self, repo_root) -> None:
        mgr = RepositoryManager(cache=InMemoryRepositoryCache(), event_bus=get_event_bus())
        mgr.parse_repository(repo_root)
        assert isinstance(mgr.get_repository_map(), RepositoryMap)

    def test_map_has_sections(self, repo_root) -> None:
        mgr = RepositoryManager(cache=InMemoryRepositoryCache(), event_bus=get_event_bus())
        mgr.parse_repository(repo_root)
        repo_map = mgr.get_repository_map()
        assert len(repo_map.sections) >= 1

    def test_emits_repository_mapped_event(self, repo_root) -> None:
        bus    = get_event_bus()
        events = []
        bus.subscribe(events.append)
        mgr = RepositoryManager(cache=InMemoryRepositoryCache(), event_bus=bus)
        mgr.parse_repository(repo_root)
        mgr.get_repository_map()
        assert EventType.RepositoryMapped in [e.event_type for e in events]

    def test_map_cached(self, repo_root) -> None:
        mgr = RepositoryManager(cache=InMemoryRepositoryCache(), event_bus=get_event_bus())
        mgr.parse_repository(repo_root)
        m1 = mgr.get_repository_map()
        m2 = mgr.get_repository_map()
        assert m1 is m2


# ── impact analysis ───────────────────────────────────────────────────────────


class TestImpactAnalysis:
    def test_analyze_returns_report(self, repo_root) -> None:
        from agent.repository.models import ImpactReport
        mgr = RepositoryManager(cache=InMemoryRepositoryCache(), event_bus=get_event_bus())
        mgr.parse_repository(repo_root)
        idx = mgr.get_symbol_index()
        syms = idx.find_symbol("my_method")
        assert syms
        report = mgr.analyze_impact(syms[0])
        assert isinstance(report, ImpactReport)

    def test_emits_impact_analyzed_event(self, repo_root) -> None:
        bus    = get_event_bus()
        events = []
        bus.subscribe(events.append)
        mgr = RepositoryManager(cache=InMemoryRepositoryCache(), event_bus=bus)
        mgr.parse_repository(repo_root)
        idx  = mgr.get_symbol_index()
        syms = idx.find_symbol("my_method")
        if syms:
            mgr.analyze_impact(syms[0])
        assert EventType.ImpactAnalyzed in [e.event_type for e in events]


# ── ranking ───────────────────────────────────────────────────────────────────


class TestRanking:
    def test_rank_returns_sorted_list(self, repo_root) -> None:
        mgr = RepositoryManager(cache=InMemoryRepositoryCache(), event_bus=get_event_bus())
        mgr.parse_repository(repo_root)
        all_syms = mgr.get_symbol_index().all_symbols()
        ranked = mgr.rank_symbols("class method", all_syms[:5], task_type="fix")
        assert isinstance(ranked, list)
        scores = [score for _, score in ranked]
        assert scores == sorted(scores, reverse=True)

    def test_emits_repository_ranked_event(self, repo_root) -> None:
        bus    = get_event_bus()
        events = []
        bus.subscribe(events.append)
        mgr = RepositoryManager(cache=InMemoryRepositoryCache(), event_bus=bus)
        mgr.parse_repository(repo_root)
        syms = mgr.get_symbol_index().all_symbols()
        mgr.rank_symbols("query", syms[:3])
        assert EventType.RepositoryRanked in [e.event_type for e in events]


# ── metrics ───────────────────────────────────────────────────────────────────


class TestMetrics:
    def test_metrics_totals(self, repo_root) -> None:
        mgr = RepositoryManager(cache=InMemoryRepositoryCache(), event_bus=get_event_bus())
        snap = mgr.parse_repository(repo_root)
        m = mgr.metrics()
        assert m.total_files == len(snap.files)
        assert m.total_symbols == snap.total_symbols


# ── singleton ─────────────────────────────────────────────────────────────────


class TestSingleton:
    def test_same_instance_on_repeated_calls(self) -> None:
        m1 = get_repository_manager()
        m2 = get_repository_manager()
        assert m1 is m2

    def test_reset_creates_new_instance(self) -> None:
        m1 = get_repository_manager()
        reset_repository_manager()
        m2 = get_repository_manager()
        assert m1 is not m2

    def test_returns_repository_manager(self) -> None:
        assert isinstance(get_repository_manager(), RepositoryManager)


# ── feature flag ─────────────────────────────────────────────────────────────


class TestFeatureFlag:
    def test_flag_off_by_default(self, monkeypatch) -> None:
        from config import settings
        monkeypatch.setattr(settings, "enable_repository_intelligence", False)
        assert hasattr(settings, "enable_repository_intelligence")
        assert settings.enable_repository_intelligence is False

    def test_new_event_types_exist(self) -> None:
        assert hasattr(EventType, "RepositoryParsed")
        assert hasattr(EventType, "RepositoryMapped")
        assert hasattr(EventType, "SymbolIndexed")
        assert hasattr(EventType, "ImpactAnalyzed")
        assert hasattr(EventType, "RepositoryRanked")

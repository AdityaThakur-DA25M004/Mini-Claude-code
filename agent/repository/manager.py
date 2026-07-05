"""RepositoryManager: orchestrates parsing, graph building, and analysis.

All heavy computation (parsing, graph construction) is triggered on demand.
Results are cached in :class:`~agent.repository.cache.InMemoryRepositoryCache`.
All dependencies are injectable for testability.

Singleton pattern mirrors ``agent/historian/instance.py`` and
``agent/run_manager/manager.py``.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from agent.historian.bus import get_event_bus
from agent.historian.context import get_session_id
from agent.historian.events import Event, EventBus, EventType
from agent.repository.cache import InMemoryRepositoryCache
from agent.repository.call_graph import CallGraph
from agent.repository.dependency_graph import DependencyGraph
from agent.repository.exceptions import ManagerError
from agent.repository.impact import ImpactAnalyzer
from agent.repository.import_graph import ImportGraph
from agent.repository.index.index_manager import IndexManager
from agent.repository.models import (
    ImpactReport,
    RepositoryFile,
    RepositoryMap,
    RepositoryMetrics,
    RepositorySnapshot,
    RepositorySymbol,
)
from agent.repository.parser import PythonParser
from agent.repository.providers import ParserProvider
from agent.repository.ranking import RankingEngine
from agent.repository.repository_map import RepositoryMapBuilder
from agent.repository.symbol_graph import SymbolGraph
from agent.repository.symbol_index import SymbolIndex

_TOOL_NAME = "repository_manager"

# Directories excluded during recursive file discovery
_EXCLUDE_DIRS = frozenset({
    "__pycache__", ".venv", ".git", ".github", "node_modules",
    "repo_index", ".pytest_cache", ".cache", ".agents", ".claude",
    "mini_claude_code.egg-info",
})


class RepositoryManager:
    """Facade for all Repository Intelligence operations.

    The manager is stateless except for the injected cache — all state lives
    in the :class:`~agent.repository.cache.InMemoryRepositoryCache`.
    """

    def __init__(
        self,
        *,
        parser: ParserProvider | None = None,
        cache: InMemoryRepositoryCache | None = None,
        event_bus: EventBus | None = None,
        session_id_provider: Callable[[], str] | None = None,
        index_manager: IndexManager | None = None,
    ) -> None:
        self._parser        = parser or PythonParser()
        self._cache         = cache  or InMemoryRepositoryCache()
        self._bus           = event_bus or get_event_bus()
        self._sid           = session_id_provider or get_session_id
        self._index_manager = index_manager  # None = incremental indexing disabled

    # ── parsing ───────────────────────────────────────────────────────────────

    def parse_repository(
        self,
        root: str | Path,
        *,
        correlation_id: str = "",
        include_tests: bool = True,
    ) -> RepositorySnapshot:
        """Walk *root* and parse every ``.py`` file, returning an immutable snapshot.

        Result is stored in the cache; all derived graphs are invalidated.
        """
        t0 = time.perf_counter()
        root_path = Path(root).resolve()

        # ── Incremental path (ENABLE_INCREMENTAL_INDEXING=true) ───────────────
        if self._index_manager is not None:
            old_snapshot = self._cache.get_snapshot()
            snapshot, _ = self._index_manager.update(
                root_path,
                old_snapshot,
                correlation_id=correlation_id,
                include_tests=include_tests,
            )
            self._cache.put_snapshot(snapshot)
            elapsed_ms = (time.perf_counter() - t0) * 1000
            self._emit(
                EventType.RepositoryParsed,
                root=str(root_path),
                files=len(snapshot.files),
                symbols=snapshot.total_symbols,
                elapsed_ms=round(elapsed_ms, 2),
                correlation_id=correlation_id,
                incremental=True,
            )
            return snapshot

        # ── Full-scan path (default; flag off) ────────────────────────────────
        py_files = self._discover(root_path, include_tests=include_tests)
        files: list[RepositoryFile] = []
        for f in py_files:
            module = self._to_module(f, root_path)
            rf = self._parser.parse_file(str(f), module_name=module, correlation_id=correlation_id)
            files.append(rf)

        total_syms    = sum(len(rf.symbols)    for rf in files)
        total_imports = sum(len(rf.imports)    for rf in files)

        snapshot = RepositorySnapshot(
            correlation_id=correlation_id,
            root_path=str(root_path),
            files=tuple(files),
            total_symbols=total_syms,
            total_imports=total_imports,
        )
        self._cache.put_snapshot(snapshot)

        elapsed_ms = (time.perf_counter() - t0) * 1000
        self._emit(
            EventType.RepositoryParsed,
            root=str(root_path),
            files=len(files),
            symbols=total_syms,
            elapsed_ms=round(elapsed_ms, 2),
            correlation_id=correlation_id,
        )
        return snapshot

    # ── derived structures (lazy + cached) ───────────────────────────────────

    def get_symbol_index(
        self,
        snapshot: RepositorySnapshot | None = None,
    ) -> SymbolIndex:
        """Return the symbol index, building and caching it if necessary."""
        cached = self._cache.get_symbol_index()
        if cached is not None:
            return cached
        snap = self._require_snapshot(snapshot)
        idx = SymbolIndex(snap)
        self._cache.put_symbol_index(idx)
        self._emit(EventType.SymbolIndexed, total_symbols=snap.total_symbols)
        return idx

    def get_import_graph(
        self,
        snapshot: RepositorySnapshot | None = None,
    ) -> ImportGraph:
        """Return the import graph, building and caching it if necessary."""
        cached = self._cache.get_import_graph()
        if cached is not None:
            return cached
        snap = self._require_snapshot(snapshot)
        graph = ImportGraph(snap)
        self._cache.put_import_graph(graph)
        return graph

    def get_call_graph(
        self,
        snapshot: RepositorySnapshot | None = None,
    ) -> CallGraph:
        """Return the call graph, building and caching it if necessary."""
        cached = self._cache.get_call_graph()
        if cached is not None:
            return cached
        snap = self._require_snapshot(snapshot)
        graph = CallGraph(snap)
        self._cache.put_call_graph(graph)
        return graph

    def get_dependency_graph(
        self,
        snapshot: RepositorySnapshot | None = None,
    ) -> DependencyGraph:
        """Return the dependency graph, building and caching it if necessary."""
        cached = self._cache.get_dependency_graph()
        if cached is not None:
            return cached
        snap = self._require_snapshot(snapshot)
        graph = DependencyGraph(snap)
        self._cache.put_dependency_graph(graph)
        return graph

    def get_symbol_graph(
        self,
        snapshot: RepositorySnapshot | None = None,
    ) -> SymbolGraph:
        """Return the symbol graph, building and caching it if necessary."""
        cached = self._cache.get_symbol_graph()
        if cached is not None:
            return cached
        snap  = self._require_snapshot(snapshot)
        index = self.get_symbol_index(snap)
        graph = SymbolGraph(snap, index)
        self._cache.put_symbol_graph(graph)
        return graph

    def get_repository_map(
        self,
        snapshot: RepositorySnapshot | None = None,
        *,
        correlation_id: str = "",
    ) -> RepositoryMap:
        """Return the repository map, building and caching it if necessary."""
        cached = self._cache.get_repository_map()
        if cached is not None:
            return cached
        snap     = self._require_snapshot(snapshot)
        repo_map = RepositoryMapBuilder().build(snap, correlation_id=correlation_id)
        self._cache.put_repository_map(repo_map)
        self._emit(
            EventType.RepositoryMapped,
            sections=len(repo_map.sections),
            total_files=repo_map.total_files,
            total_symbols=repo_map.total_symbols,
        )
        return repo_map

    # ── analysis ──────────────────────────────────────────────────────────────

    def analyze_impact(
        self,
        symbol: RepositorySymbol,
        *,
        snapshot: RepositorySnapshot | None = None,
        correlation_id: str = "",
    ) -> ImpactReport:
        """Compute an :class:`ImpactReport` for *symbol*."""
        snap         = self._require_snapshot(snapshot)
        import_graph = self.get_import_graph(snap)
        call_graph   = self.get_call_graph(snap)
        report = ImpactAnalyzer().analyze(
            symbol, snap, import_graph, call_graph, correlation_id=correlation_id
        )
        self._emit(
            EventType.ImpactAnalyzed,
            symbol=symbol.name,
            risk=report.estimated_risk,
            direct_callers=len(report.direct_callers),
            correlation_id=correlation_id,
        )
        return report

    def rank_symbols(
        self,
        query: str,
        candidates: list[RepositorySymbol],
        *,
        task_type: str = "",
        semantic_scores: dict[str, float] | None = None,
        snapshot: RepositorySnapshot | None = None,
    ) -> list[tuple[RepositorySymbol, float]]:
        """Return *candidates* ranked by combined graph-aware score."""
        call_graph = import_graph = None
        try:
            snap       = self._require_snapshot(snapshot)
            call_graph   = self.get_call_graph(snap)
            import_graph = self.get_import_graph(snap)
        except ManagerError:
            pass

        ranked = RankingEngine().rank(
            query,
            candidates,
            task_type=task_type,
            call_graph=call_graph,
            import_graph=import_graph,
            semantic_scores=semantic_scores,
        )
        self._emit(
            EventType.RepositoryRanked,
            query=query[:100],
            candidates=len(candidates),
            task_type=task_type,
        )
        return ranked

    # ── advisory (Repository Intelligence 2.0) ────────────────────────────────

    def snapshot(self, snapshot: RepositorySnapshot | None = None) -> RepositorySnapshot:
        """Return the active snapshot (the given one, or the cached one).

        Additive public accessor so advisory callers can iterate files without
        reaching into the cache; raises :class:`ManagerError` if none is cached.
        """
        return self._require_snapshot(snapshot)

    def has_snapshot(self) -> bool:
        """True when a snapshot has already been parsed (advisory is available)."""
        return self._cache.get_snapshot() is not None

    def recommend(
        self,
        objective: str,
        *,
        task_type: str = "",
        strategy: Any = None,
        explored: set[str] | None = None,
        prior_searches: list[str] | None = None,
        focus_files: list[str] | None = None,
        limit: int = 8,
        snapshot: RepositorySnapshot | None = None,
    ) -> Any:
        """Rank what to explore/edit next for *objective* (Requirement 1).

        Wires the cached graphs into :class:`~agent.repository.advisor.RepositoryAdvisor`.
        """
        from agent.repository.advisor import RepositoryAdvisor
        from agent.repository.exploration import choose_strategy

        snap = self._require_snapshot(snapshot)
        cov = self.coverage(explored, snapshot=snap)
        chosen = strategy or choose_strategy(task_type, cov, objective)
        result = RepositoryAdvisor().recommend(
            objective,
            snap,
            symbol_index=self.get_symbol_index(snap),
            call_graph=self.get_call_graph(snap),
            import_graph=self.get_import_graph(snap),
            dependency_graph=self.get_dependency_graph(snap),
            repo_map=self.get_repository_map(snap),
            task_type=task_type,
            strategy=chosen,
            explored=explored,
            prior_searches=prior_searches,
            focus_files=focus_files,
            coverage=cov,
            limit=limit,
        )
        self._emit(
            EventType.RepositoryRanked,
            query=objective[:100],
            candidates=result.metadata.get("candidates", 0),
            task_type=task_type,
        )
        return result

    def coverage(
        self,
        explored: set[str] | None,
        *,
        snapshot: RepositorySnapshot | None = None,
    ) -> Any:
        """Estimate repository/subsystem coverage from an explored set (Requirement 2)."""
        from agent.repository import coverage as coverage_mod

        snap = self._require_snapshot(snapshot)
        return coverage_mod.compute(
            snap,
            self.get_repository_map(snap),
            explored,
            import_graph=self.get_import_graph(snap),
            call_graph=self.get_call_graph(snap),
        )

    def architectural_overview(
        self,
        *,
        objective: str = "",
        snapshot: RepositorySnapshot | None = None,
    ) -> Any:
        """Build a pre-edit architectural understanding (Requirement 5)."""
        from agent.repository import exploration as exploration_mod

        snap = self._require_snapshot(snapshot)
        return exploration_mod.build_overview(
            snap,
            self.get_repository_map(snap),
            import_graph=self.get_import_graph(snap),
            call_graph=self.get_call_graph(snap),
            objective=objective,
        )

    def metrics(self, snapshot: RepositorySnapshot | None = None) -> RepositoryMetrics:
        """Compute aggregate statistics from the snapshot (or cached one)."""
        snap = self._require_snapshot(snapshot)
        parse_errors = sum(1 for rf in snap.files if rf.parse_error)
        total_calls  = sum(len(rf.call_edges) for rf in snap.files)
        return RepositoryMetrics(
            total_files=len(snap.files),
            total_symbols=snap.total_symbols,
            total_imports=snap.total_imports,
            total_calls=total_calls,
            parse_errors=parse_errors,
            correlation_id=snap.correlation_id,
        )

    # ── internals ─────────────────────────────────────────────────────────────

    def _require_snapshot(self, snapshot: RepositorySnapshot | None) -> RepositorySnapshot:
        snap = snapshot or self._cache.get_snapshot()
        if snap is None:
            raise ManagerError(
                "No repository snapshot available. Call parse_repository() first."
            )
        return snap

    def _discover(self, root: Path, *, include_tests: bool) -> list[Path]:
        """Return all .py files under *root*, excluding known non-project dirs."""
        result: list[Path] = []
        for f in sorted(root.rglob("*.py")):
            if any(part in _EXCLUDE_DIRS for part in f.parts):
                continue
            if not include_tests and "test" in f.name:
                continue
            result.append(f)
        return result

    @staticmethod
    def _to_module(file_path: Path, root: Path) -> str:
        """Convert an absolute file path to a dotted Python module name."""
        try:
            rel = file_path.relative_to(root)
        except ValueError:
            return file_path.stem

        parts = list(rel.parts)
        if parts and parts[-1] == "__init__.py":
            parts = parts[:-1]
        elif parts and parts[-1].endswith(".py"):
            parts[-1] = parts[-1][:-3]
        return ".".join(parts) if parts else file_path.stem

    def _emit(self, event_type: EventType, **payload: Any) -> None:
        try:
            self._bus.publish(
                Event(
                    session_id=self._sid(),
                    tool_name=_TOOL_NAME,
                    event_type=event_type,
                    metadata=dict(payload),
                )
            )
        except Exception:
            pass  # event emission must never crash analysis


# ── process-wide singleton ────────────────────────────────────────────────────

_repository_manager: RepositoryManager | None = None


def get_repository_manager(**kwargs: Any) -> RepositoryManager:
    """Return the process-wide RepositoryManager, creating it on first call."""
    global _repository_manager
    if _repository_manager is None:
        _repository_manager = RepositoryManager(**kwargs)
    return _repository_manager


def reset_repository_manager() -> None:
    """Drop the global RepositoryManager (for tests)."""
    global _repository_manager
    _repository_manager = None

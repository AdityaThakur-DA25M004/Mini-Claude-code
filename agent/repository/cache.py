"""InMemoryRepositoryCache: caches parsed graphs and derived structures."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from agent.repository.call_graph import CallGraph
    from agent.repository.dependency_graph import DependencyGraph
    from agent.repository.import_graph import ImportGraph
    from agent.repository.models import RepositoryMap, RepositorySnapshot
    from agent.repository.symbol_graph import SymbolGraph
    from agent.repository.symbol_index import SymbolIndex


class InMemoryRepositoryCache:
    """Process-lifetime cache for the repository snapshot and all derived structures.

    Invalidation policy: when a new snapshot is stored, all derived caches
    (graphs, index, map) are cleared automatically.
    """

    def __init__(self) -> None:
        self._snapshot:         "RepositorySnapshot | None" = None
        self._import_graph:     "ImportGraph | None" = None
        self._call_graph:       "CallGraph | None" = None
        self._dependency_graph: "DependencyGraph | None" = None
        self._symbol_index:     "SymbolIndex | None" = None
        self._symbol_graph:     "SymbolGraph | None" = None
        self._repository_map:   "RepositoryMap | None" = None

    # ── snapshot ──────────────────────────────────────────────────────────────

    def get_snapshot(self) -> "RepositorySnapshot | None":
        return self._snapshot

    def put_snapshot(self, snapshot: "RepositorySnapshot") -> None:
        """Store snapshot and invalidate all derived caches."""
        self._snapshot         = snapshot
        self._import_graph     = None
        self._call_graph       = None
        self._dependency_graph = None
        self._symbol_index     = None
        self._symbol_graph     = None
        self._repository_map   = None

    # ── graphs ────────────────────────────────────────────────────────────────

    def get_import_graph(self) -> "ImportGraph | None":
        return self._import_graph

    def put_import_graph(self, graph: "ImportGraph") -> None:
        self._import_graph = graph

    def get_call_graph(self) -> "CallGraph | None":
        return self._call_graph

    def put_call_graph(self, graph: "CallGraph") -> None:
        self._call_graph = graph

    def get_dependency_graph(self) -> "DependencyGraph | None":
        return self._dependency_graph

    def put_dependency_graph(self, graph: "DependencyGraph") -> None:
        self._dependency_graph = graph

    def get_symbol_graph(self) -> "SymbolGraph | None":
        return self._symbol_graph

    def put_symbol_graph(self, graph: "SymbolGraph") -> None:
        self._symbol_graph = graph

    # ── index and map ─────────────────────────────────────────────────────────

    def get_symbol_index(self) -> "SymbolIndex | None":
        return self._symbol_index

    def put_symbol_index(self, index: "SymbolIndex") -> None:
        self._symbol_index = index

    def get_repository_map(self) -> "RepositoryMap | None":
        return self._repository_map

    def put_repository_map(self, repo_map: "RepositoryMap") -> None:
        self._repository_map = repo_map

    # ── lifecycle ─────────────────────────────────────────────────────────────

    def clear(self) -> None:
        """Remove all cached objects."""
        self._snapshot         = None
        self._import_graph     = None
        self._call_graph       = None
        self._dependency_graph = None
        self._symbol_index     = None
        self._symbol_graph     = None
        self._repository_map   = None

"""Protocol interfaces for Repository Intelligence dependency injection.

All protocols are ``@runtime_checkable`` so PlannerStack can verify
that an injected provider satisfies the interface at test time.
"""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class ParserProvider(Protocol):
    """Parses a single source file into a RepositoryFile."""

    def parse_file(
        self,
        file_path: str,
        *,
        module_name: str = "",
        correlation_id: str = "",
    ) -> Any: ...


@runtime_checkable
class GraphProvider(Protocol):
    """Provides import and call graphs from a snapshot."""

    def get_import_graph(self, snapshot: Any = None) -> Any: ...

    def get_call_graph(self, snapshot: Any = None) -> Any: ...


@runtime_checkable
class ImpactProvider(Protocol):
    """Computes impact reports for individual symbols."""

    def analyze_impact(
        self,
        symbol: Any,
        *,
        snapshot: Any = None,
        correlation_id: str = "",
    ) -> Any: ...


@runtime_checkable
class RankingProvider(Protocol):
    """Ranks symbol candidates for a query."""

    def rank_symbols(
        self,
        query: str,
        candidates: list,
        *,
        task_type: str = "",
        semantic_scores: dict | None = None,
        snapshot: Any = None,
    ) -> list: ...


@runtime_checkable
class RepositoryProvider(Protocol):
    """Composite interface consumed by PlannerStack."""

    def get_repository_map(self, snapshot: Any = None) -> Any: ...

    def analyze_impact(
        self,
        symbol: Any,
        *,
        snapshot: Any = None,
        correlation_id: str = "",
    ) -> Any: ...

    def rank_symbols(
        self,
        query: str,
        candidates: list,
        *,
        task_type: str = "",
        semantic_scores: dict | None = None,
        snapshot: Any = None,
    ) -> list: ...

    def get_symbol_index(self, snapshot: Any = None) -> Any: ...

    def get_call_graph(self, snapshot: Any = None) -> Any: ...

    def get_import_graph(self, snapshot: Any = None) -> Any: ...

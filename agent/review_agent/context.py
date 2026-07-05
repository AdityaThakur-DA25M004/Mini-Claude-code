"""Repository context for deterministic review checks.

Bundles the cached repository structures (snapshot + graphs + impact analyzer)
so the checks and verification modules can reason about blast radius, tests, and
imports without each re-fetching. Degrades gracefully: when no snapshot has been
parsed, :func:`build` returns ``None`` and repo-dependent checks are skipped.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from agent.repository.call_graph import CallGraph
    from agent.repository.dependency_graph import DependencyGraph
    from agent.repository.impact import ImpactAnalyzer
    from agent.repository.import_graph import ImportGraph
    from agent.repository.models import RepositorySnapshot
    from agent.repository.symbol_index import SymbolIndex


@dataclass(slots=True)
class RepoContext:
    """Cached repository structures for one review pass."""

    snapshot:         RepositorySnapshot
    symbol_index:     SymbolIndex
    call_graph:       CallGraph
    import_graph:     ImportGraph
    dependency_graph: DependencyGraph
    impact:           ImpactAnalyzer

    def module_names(self) -> set[str]:
        return {rf.module_name for rf in self.snapshot.files if rf.module_name}


def build() -> RepoContext | None:
    """Assemble a :class:`RepoContext` from the singleton manager, or ``None``."""
    try:
        from agent.repository.impact import ImpactAnalyzer
        from agent.repository.manager import get_repository_manager

        mgr = get_repository_manager()
        if not mgr.has_snapshot():
            return None
        snap = mgr.snapshot()
        return RepoContext(
            snapshot=snap,
            symbol_index=mgr.get_symbol_index(snap),
            call_graph=mgr.get_call_graph(snap),
            import_graph=mgr.get_import_graph(snap),
            dependency_graph=mgr.get_dependency_graph(snap),
            impact=ImpactAnalyzer(),
        )
    except Exception:  # pragma: no cover - defensive
        return None

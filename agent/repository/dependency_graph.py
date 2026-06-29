"""DependencyGraph: module-level dependency graph derived from imports."""

from __future__ import annotations

from agent.repository.models import DependencyEdge, RepositorySnapshot


class DependencyGraph:
    """Directed graph of module dependencies.

    Each edge represents ``source_module depends_on target_module``.
    Derived from :class:`~agent.repository.models.ImportEdge` records; de-duplicated
    so only one edge exists per (source, target) pair regardless of how many
    individual import statements exist.
    """

    def __init__(self, snapshot: RepositorySnapshot) -> None:
        self._edges: list[DependencyEdge] = []
        self._outgoing: dict[str, list[str]] = {}   # module → [dependencies]
        self._incoming: dict[str, list[str]] = {}   # module → [dependents]
        self._build(snapshot)

    def _build(self, snapshot: RepositorySnapshot) -> None:
        seen: set[tuple[str, str]] = set()
        for rf in snapshot.files:
            for imp in rf.imports:
                pair = (imp.source_module, imp.target_module)
                if pair in seen:
                    continue
                seen.add(pair)
                dep_type = "test" if "test" in imp.file_path.lower() else "import"
                edge = DependencyEdge(
                    source_module=imp.source_module,
                    target_module=imp.target_module,
                    dependency_type=dep_type,
                    correlation_id=imp.correlation_id,
                )
                self._edges.append(edge)
                self._outgoing.setdefault(imp.source_module, []).append(imp.target_module)
                self._incoming.setdefault(imp.target_module, []).append(imp.source_module)

    # ── public API ─────────────────────────────────────────────────────────────

    def dependencies_of(self, module: str) -> list[str]:
        """Return all modules that *module* directly depends on."""
        return list(self._outgoing.get(module, []))

    def dependents_of(self, module: str) -> list[str]:
        """Return all modules that directly depend on *module*."""
        return list(self._incoming.get(module, []))

    def all_modules(self) -> list[str]:
        """Return every module name that appears as a source dependency."""
        return list(self._outgoing.keys())

    @property
    def edges(self) -> list[DependencyEdge]:
        return list(self._edges)

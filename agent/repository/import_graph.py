"""ImportGraph: directed module-level import graph."""

from __future__ import annotations

from agent.repository.models import ImportEdge, RepositorySnapshot


class ImportGraph:
    """Directed graph where each edge is ``source_module → target_module``.

    Built from the :class:`~agent.repository.models.ImportEdge` records
    stored on each :class:`~agent.repository.models.RepositoryFile`.
    """

    def __init__(self, snapshot: RepositorySnapshot) -> None:
        self._outgoing: dict[str, list[str]] = {}   # module → [modules it imports]
        self._incoming: dict[str, list[str]] = {}   # module → [modules that import it]
        self._edges: list[ImportEdge] = []
        self._build(snapshot)

    def _build(self, snapshot: RepositorySnapshot) -> None:
        for rf in snapshot.files:
            for imp in rf.imports:
                src = imp.source_module
                tgt = imp.target_module
                self._outgoing.setdefault(src, []).append(tgt)
                self._incoming.setdefault(tgt, []).append(src)
                self._edges.append(imp)

    # ── public API ─────────────────────────────────────────────────────────────

    def outgoing(self, module: str) -> list[str]:
        """Return all modules that *module* imports (outgoing edges)."""
        return list(self._outgoing.get(module, []))

    def incoming(self, module: str) -> list[str]:
        """Return all modules that import *module* (incoming edges)."""
        return list(self._incoming.get(module, []))

    def all_modules(self) -> list[str]:
        """Return every module name seen as a source in the graph."""
        return list(self._outgoing.keys())

    @property
    def edges(self) -> list[ImportEdge]:
        return list(self._edges)

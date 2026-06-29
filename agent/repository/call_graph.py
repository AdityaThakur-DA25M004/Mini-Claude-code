"""CallGraph: AST-approximate directed function call graph."""

from __future__ import annotations

from agent.repository.models import CallEdge, RepositorySnapshot


class CallGraph:
    """Directed graph of function call relationships.

    Edges are extracted from :class:`~agent.repository.models.CallEdge` records
    stored on each :class:`~agent.repository.models.RepositoryFile` by the parser.

    This is an *approximation*: the parser records every ``ast.Call`` node it
    finds inside a function body. Dynamic dispatch, higher-order functions, and
    calls through aliases are not resolved.
    """

    def __init__(self, snapshot: RepositorySnapshot) -> None:
        # callee_name → [caller_qualified_names]
        self._callers_of: dict[str, list[str]] = {}
        # caller_qualified_name → [callee_names]
        self._callees_of: dict[str, list[str]] = {}
        self._edges: list[CallEdge] = []
        self._build(snapshot)

    def _build(self, snapshot: RepositorySnapshot) -> None:
        for rf in snapshot.files:
            for edge in rf.call_edges:
                self._callers_of.setdefault(edge.callee_name, []).append(
                    edge.caller_qualified_name
                )
                self._callees_of.setdefault(edge.caller_qualified_name, []).append(
                    edge.callee_name
                )
                self._edges.append(edge)

    # ── public API ─────────────────────────────────────────────────────────────

    def callers_of(self, callee_name: str) -> list[str]:
        """Return qualified names of all functions that call *callee_name*."""
        return list(self._callers_of.get(callee_name, []))

    def callees_of(self, caller_qualified_name: str) -> list[str]:
        """Return simple names of all functions called by *caller_qualified_name*."""
        return list(self._callees_of.get(caller_qualified_name, []))

    def all_callee_names(self) -> list[str]:
        """Return all callee names seen across the entire repository."""
        return list(self._callers_of.keys())

    @property
    def edges(self) -> list[CallEdge]:
        return list(self._edges)

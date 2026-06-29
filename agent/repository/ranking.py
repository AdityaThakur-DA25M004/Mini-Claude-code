"""RankingEngine: graph-aware symbol ranking combining multiple signals."""

from __future__ import annotations

from typing import TYPE_CHECKING

from agent.repository.models import RepositorySymbol, SymbolKind

if TYPE_CHECKING:
    from agent.repository.call_graph import CallGraph
    from agent.repository.import_graph import ImportGraph


# Weight constants
_W_SEMANTIC   = 0.40   # caller-provided FAISS / embedding score
_W_NAME_EXACT = 0.30   # symbol name appears in query (or vice-versa)
_W_QUALNAME   = 0.10   # qualified name contains query
_W_TASK       = 0.10   # symbol kind matches task type
_W_CALLERS    = 0.15   # call centrality bonus (capped)
_W_PUBLIC     = 0.05   # public API bonus

# Task → relevant symbol kinds
_TASK_KINDS: dict[str, frozenset[SymbolKind]] = {
    "fix":      frozenset({SymbolKind.Function, SymbolKind.Method}),
    "test":     frozenset({SymbolKind.Function, SymbolKind.Method, SymbolKind.Class}),
    "review":   frozenset({SymbolKind.Function, SymbolKind.Method, SymbolKind.Class}),
    "refactor": frozenset({SymbolKind.Function, SymbolKind.Method, SymbolKind.Class}),
    "generate": frozenset({SymbolKind.Module, SymbolKind.Class}),
    "rename":   frozenset({SymbolKind.Function, SymbolKind.Method, SymbolKind.Class}),
}


class RankingEngine:
    """Ranks :class:`~agent.repository.models.RepositorySymbol` candidates.

    Scoring combines:
    - Semantic score (caller-provided, e.g. from FAISS retrieval)
    - Symbol / qualified-name string match against the query
    - Task-type relevance (symbol kind vs. task intent)
    - Call graph centrality (frequently-called symbols rank higher)
    - Public API bonus
    """

    def rank(
        self,
        query: str,
        candidates: list[RepositorySymbol],
        *,
        task_type: str = "",
        call_graph: "CallGraph | None" = None,
        import_graph: "ImportGraph | None" = None,
        semantic_scores: dict[str, float] | None = None,
    ) -> list[tuple[RepositorySymbol, float]]:
        """Return ``(symbol, score)`` pairs sorted descending by score.

        Args:
            query:           The user's search query or goal description.
            candidates:      Symbols to score (any subset of the snapshot).
            task_type:       Intent from the Planner Stack (e.g. "fix", "test").
            call_graph:      Optional call graph for centrality scoring.
            import_graph:    Reserved; not yet used in scoring.
            semantic_scores: ``{symbol_id: float}`` from upstream retrieval (0–1).
        """
        sem = semantic_scores or {}
        q_lower = query.lower()
        relevant_kinds = _TASK_KINDS.get(task_type, frozenset())

        scored: list[tuple[RepositorySymbol, float]] = []
        for sym in candidates:
            score = 0.0

            # Semantic score from caller (e.g. FAISS cosine similarity)
            score += sem.get(sym.symbol_id, 0.0) * _W_SEMANTIC

            # Name matching
            name_lower = sym.name.lower()
            if name_lower in q_lower or q_lower in name_lower:
                score += _W_NAME_EXACT
            if q_lower in sym.qualified_name.lower():
                score += _W_QUALNAME

            # Task relevance
            if relevant_kinds and sym.kind in relevant_kinds:
                score += _W_TASK

            # Public API bonus
            if sym.is_public:
                score += _W_PUBLIC

            # Call centrality: cap contribution at _W_CALLERS
            if call_graph is not None:
                n_callers = len(call_graph.callers_of(sym.name))
                score += min(_W_CALLERS, n_callers * 0.03)

            scored.append((sym, round(score, 6)))

        scored.sort(key=lambda x: x[1], reverse=True)
        return scored

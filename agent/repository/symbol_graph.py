"""SymbolGraph: edges between symbols based on import relationships."""

from __future__ import annotations

from agent.repository.models import (
    GraphEdge,
    GraphNode,
    RepositorySnapshot,
    SymbolKind,
)
from agent.repository.symbol_index import SymbolIndex


class SymbolGraph:
    """Directed graph of symbol-level relationships.

    Currently models import-level edges (module A imports module B).
    Call-level edges live in :class:`~agent.repository.call_graph.CallGraph`.
    """

    def __init__(self, snapshot: RepositorySnapshot, symbol_index: SymbolIndex) -> None:
        self._nodes: dict[str, GraphNode] = {}       # symbol_id → GraphNode
        self._uses:    dict[str, list[str]] = {}      # symbol_id → [target symbol_ids]
        self._used_by: dict[str, list[str]] = {}      # symbol_id → [source symbol_ids]
        self._edges: list[GraphEdge] = []
        self._build(snapshot, symbol_index)

    def _build(self, snapshot: RepositorySnapshot, index: SymbolIndex) -> None:
        # Build one node per symbol
        for rf in snapshot.files:
            for sym in rf.symbols:
                self._nodes[sym.symbol_id] = GraphNode(
                    label=sym.name,
                    kind=sym.kind,
                    file_path=sym.file_path,
                    line=sym.line,
                )

        # Add import edges: if module A imports module B, link their module symbols
        for rf in snapshot.files:
            src_syms = index.find_symbol(
                rf.module_name.split(".")[-1] if rf.module_name else ""
            )
            src_module_syms = [s for s in src_syms if s.kind is SymbolKind.Module]
            if not src_module_syms:
                continue
            src = src_module_syms[0]

            for imp in rf.imports:
                tgt_name = imp.target_module.split(".")[-1]
                tgt_syms = index.find_symbol(tgt_name)
                tgt_module_syms = [s for s in tgt_syms if s.kind is SymbolKind.Module]
                if not tgt_module_syms:
                    continue
                tgt = tgt_module_syms[0]

                edge = GraphEdge(
                    source_id=src.symbol_id,
                    target_id=tgt.symbol_id,
                    kind="imports",
                )
                self._edges.append(edge)
                self._uses.setdefault(src.symbol_id, []).append(tgt.symbol_id)
                self._used_by.setdefault(tgt.symbol_id, []).append(src.symbol_id)

    # ── public API ─────────────────────────────────────────────────────────────

    def uses(self, symbol_id: str) -> list[str]:
        """Return symbol_ids that *symbol_id* depends on."""
        return list(self._uses.get(symbol_id, []))

    def used_by(self, symbol_id: str) -> list[str]:
        """Return symbol_ids that depend on *symbol_id*."""
        return list(self._used_by.get(symbol_id, []))

    @property
    def nodes(self) -> dict[str, GraphNode]:
        return dict(self._nodes)

    @property
    def edges(self) -> list[GraphEdge]:
        return list(self._edges)

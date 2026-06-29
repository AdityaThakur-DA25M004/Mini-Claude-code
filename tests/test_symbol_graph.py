"""Tests for SymbolGraph: nodes, edges, uses/used_by."""

from __future__ import annotations

from agent.repository.models import (
    ImportEdge,
    RepositoryFile,
    RepositorySnapshot,
    RepositorySymbol,
    SymbolKind,
)
from agent.repository.symbol_graph import SymbolGraph
from agent.repository.symbol_index import SymbolIndex


def _sym(name: str, qname: str, kind: SymbolKind, path: str = "a.py") -> RepositorySymbol:
    return RepositorySymbol(name=name, qualified_name=qname, kind=kind, file_path=path, line=1)


def _imp(src: str, tgt: str) -> ImportEdge:
    return ImportEdge(source_module=src, target_module=tgt)


def _rf(path: str, module: str, syms: list, imps: list | None = None) -> RepositoryFile:
    return RepositoryFile(
        file_path=path,
        module_name=module,
        symbols=tuple(syms),
        imports=tuple(imps or []),
    )


def _snap(*files: RepositoryFile) -> RepositorySnapshot:
    return RepositorySnapshot(root_path="/r", files=files)


class TestNodes:
    def test_node_created_per_symbol(self) -> None:
        rf = _rf("a.py", "a", [_sym("a", "a", SymbolKind.Module)])
        snap = _snap(rf)
        idx = SymbolIndex(snap)
        g = SymbolGraph(snap, idx)
        assert len(g.nodes) == 1

    def test_node_kind_matches_symbol(self) -> None:
        sym = _sym("MyClass", "a.MyClass", SymbolKind.Class)
        rf = _rf("a.py", "a", [sym])
        snap = _snap(rf)
        idx = SymbolIndex(snap)
        g = SymbolGraph(snap, idx)
        node = g.nodes[sym.symbol_id]
        assert node.kind is SymbolKind.Class


class TestEdges:
    def _two_module_graph(self) -> tuple[SymbolGraph, RepositoryFile, RepositoryFile]:
        sym_a = _sym("a", "a", SymbolKind.Module, "a.py")
        sym_b = _sym("b", "b", SymbolKind.Module, "b.py")
        rf_a = _rf("a.py", "a", [sym_a], [_imp("a", "b")])
        rf_b = _rf("b.py", "b", [sym_b])
        snap = _snap(rf_a, rf_b)
        idx = SymbolIndex(snap)
        return SymbolGraph(snap, idx), rf_a, rf_b

    def test_import_edge_created(self) -> None:
        g, _, _ = self._two_module_graph()
        assert len(g.edges) >= 1

    def test_import_edge_kind(self) -> None:
        g, _, _ = self._two_module_graph()
        assert any(e.kind == "imports" for e in g.edges)


class TestUsesAndUsedBy:
    def test_empty_graph(self) -> None:
        sym = _sym("x", "x", SymbolKind.Module)
        rf = _rf("x.py", "x", [sym])
        snap = _snap(rf)
        idx = SymbolIndex(snap)
        g = SymbolGraph(snap, idx)
        assert g.uses(sym.symbol_id) == []
        assert g.used_by(sym.symbol_id) == []

    def test_schema_version_on_nodes(self) -> None:
        sym = _sym("m", "m", SymbolKind.Module)
        rf = _rf("m.py", "m", [sym])
        snap = _snap(rf)
        idx = SymbolIndex(snap)
        g = SymbolGraph(snap, idx)
        node = g.nodes[sym.symbol_id]
        assert node.schema_version == 1

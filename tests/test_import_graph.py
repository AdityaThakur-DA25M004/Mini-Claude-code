"""Tests for ImportGraph: outgoing/incoming edges, all_modules."""

from __future__ import annotations

from agent.repository.models import ImportEdge, RepositoryFile, RepositorySnapshot
from agent.repository.import_graph import ImportGraph


def _imp(src: str, tgt: str, names: tuple[str, ...] = ()) -> ImportEdge:
    return ImportEdge(
        source_module=src,
        target_module=tgt,
        names=names,
        is_from_import=bool(names),
    )


def _rf(imports: list[ImportEdge]) -> RepositoryFile:
    return RepositoryFile(file_path="x.py", imports=tuple(imports))


def _snap(*files: RepositoryFile) -> RepositorySnapshot:
    return RepositorySnapshot(root_path="/r", files=files)


class TestOutgoing:
    def test_outgoing_simple(self) -> None:
        snap = _snap(_rf([_imp("a", "b"), _imp("a", "c")]))
        g = ImportGraph(snap)
        assert set(g.outgoing("a")) == {"b", "c"}

    def test_outgoing_unknown_returns_empty(self) -> None:
        snap = _snap(_rf([_imp("a", "b")]))
        g = ImportGraph(snap)
        assert g.outgoing("z") == []

    def test_outgoing_multiple_files(self) -> None:
        snap = _snap(
            _rf([_imp("mod_a", "mod_b")]),
            _rf([_imp("mod_a", "mod_c")]),
        )
        g = ImportGraph(snap)
        assert set(g.outgoing("mod_a")) == {"mod_b", "mod_c"}


class TestIncoming:
    def test_incoming_simple(self) -> None:
        snap = _snap(_rf([_imp("a", "b"), _imp("c", "b")]))
        g = ImportGraph(snap)
        assert set(g.incoming("b")) == {"a", "c"}

    def test_incoming_unknown_returns_empty(self) -> None:
        snap = _snap(_rf([_imp("a", "b")]))
        g = ImportGraph(snap)
        assert g.incoming("orphan") == []

    def test_incoming_from_multiple_files(self) -> None:
        snap = _snap(
            _rf([_imp("x", "shared")]),
            _rf([_imp("y", "shared")]),
        )
        g = ImportGraph(snap)
        assert set(g.incoming("shared")) == {"x", "y"}


class TestEdgesAndModules:
    def test_edges_count(self) -> None:
        snap = _snap(_rf([_imp("a", "b"), _imp("a", "c"), _imp("b", "d")]))
        g = ImportGraph(snap)
        assert len(g.edges) == 3

    def test_all_modules(self) -> None:
        snap = _snap(_rf([_imp("a", "b"), _imp("c", "d")]))
        g = ImportGraph(snap)
        modules = g.all_modules()
        assert "a" in modules
        assert "c" in modules

    def test_empty_snapshot(self) -> None:
        g = ImportGraph(RepositorySnapshot(root_path="/r"))
        assert g.edges == []
        assert g.outgoing("anything") == []

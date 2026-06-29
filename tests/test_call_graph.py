"""Tests for CallGraph: callers_of, callees_of, edges."""

from __future__ import annotations

from agent.repository.call_graph import CallGraph
from agent.repository.models import CallEdge, RepositoryFile, RepositorySnapshot


def _ce(caller: str, callee: str, method: bool = False) -> CallEdge:
    return CallEdge(caller_qualified_name=caller, callee_name=callee, is_method_call=method)


def _rf(edges: list[CallEdge]) -> RepositoryFile:
    return RepositoryFile(file_path="x.py", call_edges=tuple(edges))


def _snap(*files: RepositoryFile) -> RepositorySnapshot:
    return RepositorySnapshot(root_path="/r", files=files)


class TestCallersOf:
    def test_direct_caller(self) -> None:
        snap = _snap(_rf([_ce("mod.outer", "inner")]))
        g = CallGraph(snap)
        assert "mod.outer" in g.callers_of("inner")

    def test_multiple_callers(self) -> None:
        snap = _snap(_rf([_ce("a.f", "helper"), _ce("b.g", "helper")]))
        g = CallGraph(snap)
        callers = set(g.callers_of("helper"))
        assert callers == {"a.f", "b.g"}

    def test_unknown_callee_returns_empty(self) -> None:
        snap = _snap(_rf([_ce("a.f", "x")]))
        g = CallGraph(snap)
        assert g.callers_of("nonexistent") == []

    def test_callers_across_files(self) -> None:
        snap = _snap(
            _rf([_ce("a.func", "shared")]),
            _rf([_ce("b.func", "shared")]),
        )
        g = CallGraph(snap)
        assert len(g.callers_of("shared")) == 2


class TestCalleesOf:
    def test_callees_for_caller(self) -> None:
        snap = _snap(_rf([_ce("mod.big", "small1"), _ce("mod.big", "small2")]))
        g = CallGraph(snap)
        callees = set(g.callees_of("mod.big"))
        assert callees == {"small1", "small2"}

    def test_unknown_caller_returns_empty(self) -> None:
        snap = _snap(_rf([_ce("a.f", "b")]))
        g = CallGraph(snap)
        assert g.callees_of("missing") == []


class TestEdges:
    def test_edges_count(self) -> None:
        snap = _snap(_rf([_ce("a.f", "b"), _ce("a.f", "c"), _ce("b.g", "d")]))
        g = CallGraph(snap)
        assert len(g.edges) == 3

    def test_method_call_flag_preserved(self) -> None:
        snap = _snap(_rf([_ce("cls.method", "self_helper", method=True)]))
        g = CallGraph(snap)
        assert g.edges[0].is_method_call is True

    def test_empty_snapshot(self) -> None:
        g = CallGraph(RepositorySnapshot(root_path="/r"))
        assert g.edges == []

    def test_all_callee_names(self) -> None:
        snap = _snap(_rf([_ce("a.f", "b"), _ce("c.g", "d")]))
        g = CallGraph(snap)
        names = g.all_callee_names()
        assert "b" in names and "d" in names

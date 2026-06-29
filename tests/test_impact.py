"""Tests for ImpactAnalyzer: risk scoring, callers, affected files."""

from __future__ import annotations

from agent.repository.call_graph import CallGraph
from agent.repository.impact import ImpactAnalyzer
from agent.repository.import_graph import ImportGraph
from agent.repository.models import (
    CallEdge,
    ImportEdge,
    RepositoryFile,
    RepositorySnapshot,
    RepositorySymbol,
    SymbolKind,
)


def _sym(name: str, file_path: str = "a.py", is_public: bool = True) -> RepositorySymbol:
    return RepositorySymbol(
        name=name,
        qualified_name=f"mod.{name}",
        kind=SymbolKind.Function,
        file_path=file_path,
        line=1,
        is_public=is_public,
    )


def _ce(caller: str, callee: str) -> CallEdge:
    return CallEdge(caller_qualified_name=caller, callee_name=callee)


def _ie(src: str, tgt: str, names: tuple[str, ...] = ()) -> ImportEdge:
    return ImportEdge(source_module=src, target_module=tgt, names=names, is_from_import=bool(names))


def _rf(path: str, module: str = "", calls: list | None = None, imps: list | None = None) -> RepositoryFile:
    return RepositoryFile(
        file_path=path,
        module_name=module,
        call_edges=tuple(calls or []),
        imports=tuple(imps or []),
    )


def _snap(*files: RepositoryFile) -> RepositorySnapshot:
    return RepositorySnapshot(root_path="/r", files=files)


class TestDirectCallers:
    def test_single_direct_caller(self) -> None:
        sym = _sym("my_func", "a.py")
        rf_src = _rf("a.py", "a")
        rf_cal = _rf("b.py", "b", calls=[_ce("b.main", "my_func")])
        snap = _snap(rf_src, rf_cal)
        report = ImpactAnalyzer().analyze(sym, snap, ImportGraph(snap), CallGraph(snap))
        assert "b.main" in report.direct_callers

    def test_no_callers(self) -> None:
        sym = _sym("orphan", "a.py")
        snap = _snap(_rf("a.py", "a"))
        report = ImpactAnalyzer().analyze(sym, snap, ImportGraph(snap), CallGraph(snap))
        assert report.direct_callers == ()


class TestAffectedFiles:
    def test_call_marks_file_affected(self) -> None:
        sym = _sym("target", "src.py")
        rf_src  = _rf("src.py", "src")
        rf_user = _rf("user.py", "user", calls=[_ce("user.fn", "target")])
        snap = _snap(rf_src, rf_user)
        report = ImpactAnalyzer().analyze(sym, snap, ImportGraph(snap), CallGraph(snap))
        assert "user.py" in report.affected_files

    def test_import_marks_file_affected(self) -> None:
        sym = _sym("helper", "lib.py")
        rf_lib    = _rf("lib.py", "lib")
        rf_client = _rf("client.py", "client", imps=[_ie("client", "lib", ("helper",))])
        snap = _snap(rf_lib, rf_client)
        report = ImpactAnalyzer().analyze(sym, snap, ImportGraph(snap), CallGraph(snap))
        assert "client.py" in report.affected_files


class TestRiskScore:
    def test_public_symbol_raises_risk(self) -> None:
        sym_pub  = _sym("pub",  "a.py", is_public=True)
        sym_priv = _sym("priv", "a.py", is_public=False)
        snap = _snap(_rf("a.py", "a"))
        ig = ImportGraph(snap)
        cg = CallGraph(snap)
        pub_risk  = ImpactAnalyzer().analyze(sym_pub,  snap, ig, cg).estimated_risk
        priv_risk = ImpactAnalyzer().analyze(sym_priv, snap, ig, cg).estimated_risk
        assert pub_risk > priv_risk

    def test_risk_bounded_between_0_and_1(self) -> None:
        sym = _sym("popular")
        many_callers = [_ce(f"m.f{i}", "popular") for i in range(20)]
        snap = _snap(_rf("a.py", "a", calls=many_callers))
        report = ImpactAnalyzer().analyze(sym, snap, ImportGraph(snap), CallGraph(snap))
        assert 0.0 <= report.estimated_risk <= 1.0

    def test_is_public_api_change_reflects_visibility(self) -> None:
        sym_pub  = _sym("pub",  is_public=True)
        sym_priv = _sym("priv", is_public=False)
        snap = _snap(_rf("a.py", "a"))
        ig = ImportGraph(snap)
        cg = CallGraph(snap)
        assert ImpactAnalyzer().analyze(sym_pub,  snap, ig, cg).is_public_api_change is True
        assert ImpactAnalyzer().analyze(sym_priv, snap, ig, cg).is_public_api_change is False


class TestModel:
    def test_report_is_frozen(self) -> None:
        from pydantic import ValidationError
        sym = _sym("f")
        snap = _snap(_rf("a.py", "a"))
        report = ImpactAnalyzer().analyze(sym, snap, ImportGraph(snap), CallGraph(snap))
        with pytest.raises((TypeError, ValidationError)):
            report.estimated_risk = 0.99  # type: ignore[misc]

    def test_schema_version(self) -> None:
        sym = _sym("f")
        snap = _snap(_rf("a.py", "a"))
        report = ImpactAnalyzer().analyze(sym, snap, ImportGraph(snap), CallGraph(snap))
        assert report.schema_version == 1

    def test_symbol_id_propagated(self) -> None:
        sym = _sym("f")
        snap = _snap(_rf("a.py", "a"))
        report = ImpactAnalyzer().analyze(sym, snap, ImportGraph(snap), CallGraph(snap))
        assert report.symbol_id == sym.symbol_id


import pytest

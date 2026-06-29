"""Tests for SymbolIndex: find_symbol, find_definitions, find_references."""

from __future__ import annotations

import pytest

from agent.repository.models import (
    ImportEdge,
    RepositoryFile,
    RepositorySnapshot,
    RepositorySymbol,
    SymbolKind,
)
from agent.repository.symbol_index import SymbolIndex


def _sym(name: str, qualified_name: str, kind: SymbolKind, file_path: str = "a.py") -> RepositorySymbol:
    return RepositorySymbol(
        name=name,
        qualified_name=qualified_name,
        kind=kind,
        file_path=file_path,
        line=1,
    )


def _imp(source: str, target: str, names: tuple[str, ...] = (), file_path: str = "a.py") -> ImportEdge:
    return ImportEdge(
        source_module=source,
        target_module=target,
        names=names,
        is_from_import=bool(names),
        file_path=file_path,
    )


def _snapshot(*files: RepositoryFile) -> RepositorySnapshot:
    return RepositorySnapshot(root_path="/root", files=files)


def _file(path: str, syms: list[RepositorySymbol], imps: list[ImportEdge] | None = None) -> RepositoryFile:
    return RepositoryFile(file_path=path, symbols=tuple(syms), imports=tuple(imps or []))


class TestFindSymbol:
    def _make_index(self) -> SymbolIndex:
        syms = [
            _sym("MyClass",   "mod.MyClass",          SymbolKind.Class),
            _sym("my_func",   "mod.my_func",           SymbolKind.Function),
            _sym("my_method", "mod.MyClass.my_method", SymbolKind.Method),
            _sym("MyClass",   "other.MyClass",         SymbolKind.Class, "b.py"),
        ]
        rf = _file("a.py", syms[:3])
        rf2 = _file("b.py", [syms[3]])
        return SymbolIndex(_snapshot(rf, rf2))

    def test_find_returns_list(self) -> None:
        idx = self._make_index()
        assert isinstance(idx.find_symbol("my_func"), list)

    def test_find_by_simple_name(self) -> None:
        idx = self._make_index()
        assert len(idx.find_symbol("my_func")) == 1

    def test_find_name_in_multiple_files(self) -> None:
        idx = self._make_index()
        results = idx.find_symbol("MyClass")
        assert len(results) == 2

    def test_find_unknown_returns_empty(self) -> None:
        idx = self._make_index()
        assert idx.find_symbol("NonExistent") == []

    def test_find_method(self) -> None:
        idx = self._make_index()
        assert len(idx.find_symbol("my_method")) == 1
        assert idx.find_symbol("my_method")[0].kind is SymbolKind.Method


class TestFindDefinitions:
    def _make_index(self) -> SymbolIndex:
        sym = _sym("MyClass", "mod.MyClass", SymbolKind.Class)
        return SymbolIndex(_snapshot(_file("a.py", [sym])))

    def test_find_by_qualified_name(self) -> None:
        idx = self._make_index()
        result = idx.find_definitions("mod.MyClass")
        assert result is not None
        assert result.name == "MyClass"

    def test_find_unknown_returns_none(self) -> None:
        idx = self._make_index()
        assert idx.find_definitions("mod.Missing") is None

    def test_returns_single_symbol(self) -> None:
        idx = self._make_index()
        result = idx.find_definitions("mod.MyClass")
        assert isinstance(result, RepositorySymbol)


class TestFindReferences:
    def _make_index(self) -> SymbolIndex:
        sym = _sym("authenticate", "auth.authenticate", SymbolKind.Function)
        rf_src = _file("auth.py", [sym])
        rf_consumer = _file("views.py", [], [_imp("views", "auth", ("authenticate",))])
        return SymbolIndex(_snapshot(rf_src, rf_consumer))

    def test_finds_import_reference(self) -> None:
        idx = self._make_index()
        refs = idx.find_references("authenticate")
        assert len(refs) == 1

    def test_ref_points_to_consumer_file(self) -> None:
        idx = self._make_index()
        refs = idx.find_references("authenticate")
        assert refs[0].file_path == "views.py"

    def test_unknown_name_returns_empty(self) -> None:
        idx = self._make_index()
        assert idx.find_references("nonexistent") == []


class TestSymbolsInFile:
    def test_returns_symbols_for_file(self) -> None:
        syms = [
            _sym("A", "m.A", SymbolKind.Class,    "m.py"),
            _sym("b", "m.b", SymbolKind.Function, "m.py"),
        ]
        rf = _file("m.py", syms)
        idx = SymbolIndex(_snapshot(rf))
        assert len(idx.symbols_in_file("m.py")) == 2

    def test_unknown_file_returns_empty(self) -> None:
        rf = _file("m.py", [_sym("A", "m.A", SymbolKind.Class)])
        idx = SymbolIndex(_snapshot(rf))
        assert idx.symbols_in_file("other.py") == []

    def test_all_symbols_spans_all_files(self) -> None:
        rf1 = _file("a.py", [_sym("A", "a.A", SymbolKind.Class)])
        rf2 = _file("b.py", [_sym("B", "b.B", SymbolKind.Class)])
        idx = SymbolIndex(_snapshot(rf1, rf2))
        assert len(idx.all_symbols()) == 2

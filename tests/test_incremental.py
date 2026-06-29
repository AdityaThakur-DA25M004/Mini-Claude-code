"""Tests for RebuildEngine and the full incremental path: merge, delete, unchanged."""

from __future__ import annotations

import pytest

from agent.repository.index.rebuild import RebuildEngine
from agent.repository.models import (
    CallEdge,
    ImportEdge,
    RepositoryFile,
    RepositorySnapshot,
    RepositorySymbol,
    SymbolKind,
)


def _sym(name: str, file_path: str = "a.py") -> RepositorySymbol:
    return RepositorySymbol(
        name=name, qualified_name=name, kind=SymbolKind.Function,
        file_path=file_path, line=1,
    )


def _rf(path: str, syms: list | None = None) -> RepositoryFile:
    return RepositoryFile(file_path=path, symbols=tuple(syms or []))


def _snap(*files: RepositoryFile, root: str = "/r") -> RepositorySnapshot:
    total_syms = sum(len(rf.symbols) for rf in files)
    return RepositorySnapshot(root_path=root, files=files, total_symbols=total_syms)


class TestMergeBasics:
    def test_returns_snapshot(self) -> None:
        snap = RebuildEngine().merge(None, [_rf("a.py")], root_path="/r")
        assert isinstance(snap, RepositorySnapshot)

    def test_no_old_snapshot(self) -> None:
        snap = RebuildEngine().merge(None, [_rf("a.py"), _rf("b.py")], root_path="/r")
        assert len(snap.files) == 2

    def test_root_path_preserved(self) -> None:
        snap = RebuildEngine().merge(None, [], root_path="/myrepo")
        assert snap.root_path == "/myrepo"

    def test_correlation_id_propagated(self) -> None:
        snap = RebuildEngine().merge(None, [], root_path="/r", correlation_id="abc-123")
        assert snap.correlation_id == "abc-123"


class TestMergeWithOldSnapshot:
    def test_unchanged_files_carried_over(self) -> None:
        old = _snap(_rf("a.py", [_sym("A", "a.py")]), _rf("b.py"))
        new_rf = _rf("b.py", [_sym("B", "b.py")])
        snap = RebuildEngine().merge(old, [new_rf], root_path="/r")
        paths = {rf.file_path for rf in snap.files}
        assert "a.py" in paths
        assert "b.py" in paths

    def test_reparsed_file_replaces_old(self) -> None:
        old_rf = _rf("a.py", [_sym("OldSym", "a.py")])
        old = _snap(old_rf)
        new_rf = _rf("a.py", [_sym("NewSym", "a.py")])
        snap = RebuildEngine().merge(old, [new_rf], root_path="/r")
        names = [sym.name for rf in snap.files for sym in rf.symbols]
        assert "NewSym" in names
        assert "OldSym" not in names

    def test_total_symbols_recomputed(self) -> None:
        old = _snap(_rf("a.py", [_sym("X", "a.py")]), _rf("b.py"))
        new_rf = _rf("a.py", [_sym("X1", "a.py"), _sym("X2", "a.py")])
        snap = RebuildEngine().merge(old, [new_rf], root_path="/r")
        assert snap.total_symbols == 2


class TestDeletion:
    def test_deleted_file_removed(self) -> None:
        old = _snap(_rf("a.py"), _rf("b.py"))
        snap = RebuildEngine().merge(old, [], deleted_paths=["b.py"], root_path="/r")
        paths = {rf.file_path for rf in snap.files}
        assert "b.py" not in paths
        assert "a.py" in paths

    def test_delete_all_files(self) -> None:
        old = _snap(_rf("a.py"), _rf("b.py"))
        snap = RebuildEngine().merge(old, [], deleted_paths=["a.py", "b.py"], root_path="/r")
        assert len(snap.files) == 0

    def test_empty_deleted_paths_no_removal(self) -> None:
        old = _snap(_rf("a.py"))
        snap = RebuildEngine().merge(old, [], deleted_paths=[], root_path="/r")
        assert len(snap.files) == 1


class TestWindowsPaths:
    def test_backslash_paths_normalised(self) -> None:
        old_rf = RepositoryFile(file_path="sub\\a.py")
        old = RepositorySnapshot(root_path="/r", files=(old_rf,))
        new_rf = RepositoryFile(file_path="sub/a.py")
        snap = RebuildEngine().merge(old, [new_rf], root_path="/r")
        # The reparsed file replaces the old one — only one file total
        assert len(snap.files) == 1

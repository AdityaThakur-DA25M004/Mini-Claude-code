"""Tests for RepositoryMapBuilder: sections, totals, exclusions."""

from __future__ import annotations

import os

import pytest

from agent.repository.models import RepositoryFile, RepositorySnapshot, RepositorySymbol, SymbolKind
from agent.repository.repository_map import RepositoryMapBuilder


def _sym(name: str) -> RepositorySymbol:
    return RepositorySymbol(name=name, qualified_name=name, kind=SymbolKind.Function, file_path="x.py", line=1)


def _rf(path: str, root: str, n_syms: int = 0) -> RepositoryFile:
    syms = tuple(_sym(f"s{i}") for i in range(n_syms))
    return RepositoryFile(file_path=os.path.join(root, path), symbols=syms)


class TestSections:
    def test_groups_by_top_level_dir(self) -> None:
        root = "/repo"
        snap = RepositorySnapshot(
            root_path=root,
            files=(
                _rf("agent/graph.py", root),
                _rf("agent/tools.py", root),
                _rf("tests/test_foo.py", root),
            ),
        )
        repo_map = RepositoryMapBuilder().build(snap)
        titles = {s.title for s in repo_map.sections}
        assert "agent" in titles
        assert "tests" in titles

    def test_excludes_venv_and_cache(self) -> None:
        root = "/repo"
        snap = RepositorySnapshot(
            root_path=root,
            files=(
                _rf(".venv/lib/site-packages/foo.py", root),
                _rf("__pycache__/bar.cpython-312.pyc", root),
                _rf("agent/nodes.py", root),
            ),
        )
        repo_map = RepositoryMapBuilder().build(snap)
        titles = {s.title for s in repo_map.sections}
        assert ".venv" not in titles
        assert "__pycache__" not in titles
        assert "agent" in titles

    def test_root_level_files_in_root_section(self) -> None:
        root = "/repo"
        snap = RepositorySnapshot(
            root_path=root,
            files=(_rf("config.py", root),),
        )
        repo_map = RepositoryMapBuilder().build(snap)
        assert any(s.title == "root" for s in repo_map.sections)

    def test_sections_sorted_alphabetically(self) -> None:
        root = "/repo"
        snap = RepositorySnapshot(
            root_path=root,
            files=(
                _rf("utils/helpers.py", root),
                _rf("agent/planner.py", root),
            ),
        )
        repo_map = RepositoryMapBuilder().build(snap)
        titles = [s.title for s in repo_map.sections]
        assert titles == sorted(titles)


class TestTotals:
    def test_total_files_matches_non_excluded(self) -> None:
        root = "/repo"
        snap = RepositorySnapshot(
            root_path=root,
            files=(
                _rf("agent/a.py", root),
                _rf("tests/t.py", root),
            ),
        )
        repo_map = RepositoryMapBuilder().build(snap)
        # total_files counts ALL files in the snapshot, not just non-excluded
        assert repo_map.total_files == 2

    def test_total_symbols(self) -> None:
        root = "/repo"
        snap = RepositorySnapshot(
            root_path=root,
            files=(
                _rf("agent/a.py", root, n_syms=3),
                _rf("tests/t.py", root, n_syms=2),
            ),
        )
        repo_map = RepositoryMapBuilder().build(snap)
        assert repo_map.total_symbols == 5

    def test_section_files_list_contains_paths(self) -> None:
        root = "/repo"
        snap = RepositorySnapshot(
            root_path=root,
            files=(_rf("agent/nodes.py", root),),
        )
        repo_map = RepositoryMapBuilder().build(snap)
        agent_sec = next(s for s in repo_map.sections if s.title == "agent")
        assert any("nodes.py" in f for f in agent_sec.files)


class TestModel:
    def test_map_is_frozen(self) -> None:
        from pydantic import ValidationError
        snap = RepositorySnapshot(root_path="/r")
        repo_map = RepositoryMapBuilder().build(snap)
        with pytest.raises((TypeError, ValidationError)):
            repo_map.total_files = 999  # type: ignore[misc]

    def test_schema_version(self) -> None:
        snap = RepositorySnapshot(root_path="/r")
        repo_map = RepositoryMapBuilder().build(snap)
        assert repo_map.schema_version == 1

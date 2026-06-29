"""Tests for DependencyGraph: dependencies_of, dependents_of, deduplication."""

from __future__ import annotations

from agent.repository.dependency_graph import DependencyGraph
from agent.repository.models import ImportEdge, RepositoryFile, RepositorySnapshot


def _imp(src: str, tgt: str, path: str = "src.py") -> ImportEdge:
    return ImportEdge(source_module=src, target_module=tgt, file_path=path)


def _rf(imports: list[ImportEdge]) -> RepositoryFile:
    return RepositoryFile(file_path="x.py", imports=tuple(imports))


def _snap(*files: RepositoryFile) -> RepositorySnapshot:
    return RepositorySnapshot(root_path="/r", files=files)


class TestDependenciesOf:
    def test_direct_dependency(self) -> None:
        snap = _snap(_rf([_imp("a", "b"), _imp("a", "c")]))
        g = DependencyGraph(snap)
        assert set(g.dependencies_of("a")) == {"b", "c"}

    def test_unknown_module_returns_empty(self) -> None:
        snap = _snap(_rf([_imp("a", "b")]))
        g = DependencyGraph(snap)
        assert g.dependencies_of("z") == []


class TestDependentsOf:
    def test_direct_dependent(self) -> None:
        snap = _snap(_rf([_imp("x", "shared"), _imp("y", "shared")]))
        g = DependencyGraph(snap)
        assert set(g.dependents_of("shared")) == {"x", "y"}

    def test_unknown_module_returns_empty(self) -> None:
        snap = _snap(_rf([_imp("a", "b")]))
        g = DependencyGraph(snap)
        assert g.dependents_of("orphan") == []


class TestDeduplication:
    def test_duplicate_imports_produce_single_edge(self) -> None:
        # Two import statements for same (source, target) pair
        snap = _snap(_rf([_imp("a", "b"), _imp("a", "b")]))
        g = DependencyGraph(snap)
        edges = [e for e in g.edges if e.source_module == "a" and e.target_module == "b"]
        assert len(edges) == 1

    def test_across_files_deduplicated(self) -> None:
        snap = _snap(
            _rf([_imp("a", "b")]),
            _rf([_imp("a", "b")]),
        )
        g = DependencyGraph(snap)
        edges = [e for e in g.edges if e.source_module == "a" and e.target_module == "b"]
        assert len(edges) == 1


class TestDependencyType:
    def test_test_file_gets_test_type(self) -> None:
        snap = _snap(_rf([_imp("tests.test_foo", "mymod", path="tests/test_foo.py")]))
        g = DependencyGraph(snap)
        assert g.edges[0].dependency_type == "test"

    def test_source_file_gets_import_type(self) -> None:
        snap = _snap(_rf([_imp("a", "b", path="src/a.py")]))
        g = DependencyGraph(snap)
        assert g.edges[0].dependency_type == "import"

    def test_all_modules(self) -> None:
        snap = _snap(_rf([_imp("a", "b"), _imp("c", "d")]))
        g = DependencyGraph(snap)
        assert "a" in g.all_modules()
        assert "c" in g.all_modules()

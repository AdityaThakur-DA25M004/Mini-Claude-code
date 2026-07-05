"""Exploration mode + search-strategy selection (Repository Intelligence 2.0).

Two responsibilities:

* :func:`build_overview` — before editing, assemble an architectural
  understanding of the repository (Requirement 5): subsystem summary, important
  files, important APIs, entry points, a dependency summary, and a suggested edit
  scope for the current objective.
* :func:`choose_strategy` — dynamically pick a search strategy (Requirement 6):
  breadth-first, focused, edit-verification, or test-discovery, from the task
  type and how much has been explored so far.

Both are deterministic and reuse the existing repository graphs.
"""

from __future__ import annotations

from agent.repository.advisor_models import (
    ArchitecturalOverview,
    ExplorationStrategy,
    RepositoryCoverageReport,
)
from agent.repository.advisor_util import file_centrality, is_test_file
from agent.repository.call_graph import CallGraph
from agent.repository.import_graph import ImportGraph
from agent.repository.models import RepositoryMap, RepositorySnapshot

# Task kinds/intents that imply each strategy.
_EDIT_TASKS = frozenset({"edit", "fix", "refactor", "rename", "generate", "write"})
_TEST_TASKS = frozenset({"test", "verify", "review"})
# Below this repository coverage a vague objective should sweep broadly first.
_BREADTH_COVERAGE_FLOOR = 0.15


def choose_strategy(
    task_type: str,
    coverage: RepositoryCoverageReport | None,
    objective: str,
) -> ExplorationStrategy:
    """Pick the search strategy for the current step (Requirement 6)."""
    kind = (task_type or "").lower()
    if kind in _EDIT_TASKS:
        return ExplorationStrategy.EditVerification
    if kind in _TEST_TASKS:
        return ExplorationStrategy.TestDiscovery

    repo_cov = coverage.repository_coverage if coverage else 0.0
    objective_specific = len((objective or "").split()) >= 3
    if repo_cov < _BREADTH_COVERAGE_FLOOR and not objective_specific:
        return ExplorationStrategy.BreadthFirst
    return ExplorationStrategy.Focused


def build_overview(
    snapshot: RepositorySnapshot,
    repo_map: RepositoryMap | None,
    *,
    import_graph: ImportGraph | None = None,
    call_graph: CallGraph | None = None,
    objective: str = "",
    top_n: int = 8,
) -> ArchitecturalOverview:
    """Assemble a pre-edit architectural overview (Requirement 5)."""
    centrality = file_centrality(snapshot, import_graph, call_graph)

    important_files = tuple(
        f for f, _ in sorted(centrality.items(), key=lambda kv: kv[1], reverse=True)[:top_n]
    )

    important_apis = _important_apis(snapshot, call_graph, top_n)
    entry_points = _entry_points(snapshot, import_graph, top_n)
    dependency_summary = _dependency_summary(snapshot, import_graph)
    suggested_edit_scope = _edit_scope(snapshot, objective, centrality, top_n)

    sections = repo_map.sections if repo_map else ()

    return ArchitecturalOverview(
        subsystems=sections,
        important_files=important_files,
        important_apis=important_apis,
        entry_points=entry_points,
        dependency_summary=dependency_summary,
        suggested_edit_scope=suggested_edit_scope,
        metadata={"objective": objective},
    )


def _important_apis(
    snapshot: RepositorySnapshot,
    call_graph: CallGraph | None,
    top_n: int,
) -> tuple[str, ...]:
    """Most-called public symbols, by qualified name."""
    scored: list[tuple[str, int]] = []
    for rf in snapshot.files:
        for sym in rf.symbols:
            if not sym.is_public:
                continue
            callers = len(call_graph.callers_of(sym.name)) if call_graph else 0
            scored.append((sym.qualified_name, callers))
    scored.sort(key=lambda kv: kv[1], reverse=True)
    return tuple(name for name, callers in scored[:top_n] if callers > 0) or tuple(
        name for name, _ in scored[:top_n]
    )


def _entry_points(
    snapshot: RepositorySnapshot,
    import_graph: ImportGraph | None,
    top_n: int,
) -> tuple[str, ...]:
    """Modules that import others but nothing imports them (sinks = likely mains)."""
    names = {"__main__", "app", "cli", "main", "run", "server"}
    out: list[str] = []
    for rf in snapshot.files:
        base = rf.file_path.replace("\\", "/").rsplit("/", 1)[-1]
        stem = base[:-3] if base.endswith(".py") else base
        incoming = len(import_graph.incoming(rf.module_name)) if import_graph and rf.module_name else 0
        outgoing = len(import_graph.outgoing(rf.module_name)) if import_graph and rf.module_name else 0
        if stem in names or (incoming == 0 and outgoing > 0 and rf.symbols):
            out.append(rf.file_path)
    # Prefer name-matched entry points first, keep stable order otherwise.
    out.sort(key=lambda p: (p.replace("\\", "/").rsplit("/", 1)[-1][:-3] not in names))
    return tuple(dict.fromkeys(out))[:top_n]


def _dependency_summary(
    snapshot: RepositorySnapshot,
    import_graph: ImportGraph | None,
) -> dict[str, object]:
    """Most-depended-on and most-dependent modules (fan-in / fan-out)."""
    if import_graph is None:
        return {"most_depended_on": [], "most_dependent": []}
    modules = {rf.module_name for rf in snapshot.files if rf.module_name}
    fan_in = sorted(
        ((m, len(import_graph.incoming(m))) for m in modules),
        key=lambda kv: kv[1], reverse=True,
    )
    fan_out = sorted(
        ((m, len(import_graph.outgoing(m))) for m in modules),
        key=lambda kv: kv[1], reverse=True,
    )
    return {
        "most_depended_on": [m for m, n in fan_in[:5] if n > 0],
        "most_dependent": [m for m, n in fan_out[:5] if n > 0],
    }


def _edit_scope(
    snapshot: RepositorySnapshot,
    objective: str,
    centrality: dict[str, float],
    top_n: int,
) -> tuple[str, ...]:
    """Files most likely in scope for *objective*, by name overlap + centrality."""
    if not objective:
        return ()
    terms = {t for t in objective.lower().replace("/", " ").replace(".", " ").split() if len(t) > 2}
    if not terms:
        return ()
    scored: list[tuple[str, float]] = []
    for rf in snapshot.files:
        norm = rf.file_path.replace("\\", "/").lower()
        hay = norm + " " + " ".join(s.name.lower() for s in rf.symbols)
        overlap = sum(1 for t in terms if t in hay)
        if overlap:
            scored.append((rf.file_path, overlap + centrality.get(rf.file_path, 0.0)))
    scored.sort(key=lambda kv: kv[1], reverse=True)
    # Non-test files first — you usually edit implementation, then its tests.
    scored.sort(key=lambda kv: is_test_file(kv[0]))
    return tuple(f for f, _ in scored[:top_n])

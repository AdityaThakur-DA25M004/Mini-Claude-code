"""Repository coverage estimation (Repository Intelligence 2.0, Requirement 2).

Given the execution evidence graph's ``explored`` set, estimate how much of the
repository the loop has actually seen: overall coverage, coverage of the
high-value regions specifically, per-subsystem coverage/confidence, and the
unexplored high-value files worth visiting next. This is what lets the advisor
answer "have we collected enough understanding yet?" (Requirement 7).

Deterministic and read-only — it consumes an already-parsed snapshot/map.
"""

from __future__ import annotations

from agent.repository.advisor_models import (
    RepositoryCoverageReport,
    SubsystemCoverage,
)
from agent.repository.advisor_util import (
    explored_file_tokens,
    file_centrality,
    is_explored,
)
from agent.repository.call_graph import CallGraph
from agent.repository.import_graph import ImportGraph
from agent.repository.models import RepositoryMap, RepositorySnapshot

# A file is "high value" when its centrality clears this bar.
_HIGH_VALUE_THRESHOLD = 0.25
# Enough understanding when this share of high-value files has been explored.
_SUFFICIENT_HIGH_VALUE_COVERAGE = 0.6


def compute(
    snapshot: RepositorySnapshot,
    repo_map: RepositoryMap | None,
    explored: set[str] | None,
    *,
    import_graph: ImportGraph | None = None,
    call_graph: CallGraph | None = None,
    high_value_limit: int = 10,
) -> RepositoryCoverageReport:
    """Build a :class:`RepositoryCoverageReport` from an explored-node set."""
    tokens = explored_file_tokens(explored)
    files = [rf.file_path for rf in snapshot.files]
    total = len(files)

    explored_flags = {f: is_explored(f, tokens) for f in files}
    explored_count = sum(1 for v in explored_flags.values() if v)
    repository_coverage = round(explored_count / total, 4) if total else 0.0

    # High-value files by structural centrality.
    centrality = file_centrality(snapshot, import_graph, call_graph)
    high_value = [f for f in files if centrality.get(f, 0.0) >= _HIGH_VALUE_THRESHOLD]
    hv_explored = sum(1 for f in high_value if explored_flags[f])
    explored_coverage = round(hv_explored / len(high_value), 4) if high_value else repository_coverage

    unexplored_hv = sorted(
        (f for f in high_value if not explored_flags[f]),
        key=lambda f: centrality.get(f, 0.0),
        reverse=True,
    )[:high_value_limit]

    subsystems = _subsystem_coverage(repo_map, explored_flags) if repo_map else ()

    understanding_sufficient = bool(high_value) and explored_coverage >= _SUFFICIENT_HIGH_VALUE_COVERAGE

    return RepositoryCoverageReport(
        total_files=total,
        explored_files=explored_count,
        repository_coverage=repository_coverage,
        explored_coverage=explored_coverage,
        subsystems=subsystems,
        unexplored_high_value=tuple(unexplored_hv),
        understanding_sufficient=understanding_sufficient,
        metadata={"high_value_files": len(high_value)},
    )


def _subsystem_coverage(
    repo_map: RepositoryMap,
    explored_flags: dict[str, bool],
) -> tuple[SubsystemCoverage, ...]:
    """Per-section coverage; confidence tempers coverage by section size."""
    out: list[SubsystemCoverage] = []
    for section in repo_map.sections:
        section_files = list(section.files)
        total = len(section_files)
        if not total:
            continue
        explored = sum(1 for f in section_files if explored_flags.get(f, False))
        coverage = round(explored / total, 4)
        # Small sections reach confidence faster; large ones need more absolute coverage.
        size_factor = min(1.0, total / 8.0)
        confidence = round(coverage * (0.6 + 0.4 * size_factor), 4)
        out.append(
            SubsystemCoverage(
                name=section.title,
                total_files=total,
                explored_files=explored,
                coverage=coverage,
                confidence=confidence,
            )
        )
    return tuple(out)

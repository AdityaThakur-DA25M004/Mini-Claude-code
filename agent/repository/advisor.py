"""RepositoryAdvisor: turn Repository Intelligence into an active planner input.

Where the rest of :mod:`agent.repository` *answers questions*, the advisor
*makes recommendations*. Given the current objective and what the loop has
already explored, it ranks what to look at (or edit) next across every category
the planner cares about: files, symbols, classes, functions, tests,
documentation, and likely edit locations (Requirement 1).

It is a thin orchestration layer over the existing components — :class:`RankingEngine`
for semantic + graph-aware symbol scoring, the call/import/dependency graphs for
structure, and :class:`ImpactAnalyzer` for edit blast-radius — so it introduces
no new parsing or scoring model. Deterministic and side-effect free.
"""

from __future__ import annotations

from agent.repository.advisor_models import (
    ExplorationStrategy,
    Recommendation,
    RecommendationKind,
    RecommendationSet,
    RepositoryCoverageReport,
)
from agent.repository.advisor_util import (
    explored_file_tokens,
    explored_symbol_names,
    file_centrality,
    is_explored,
    is_test_file,
    module_of,
)
from agent.repository.call_graph import CallGraph
from agent.repository.dependency_graph import DependencyGraph
from agent.repository.impact import ImpactAnalyzer
from agent.repository.import_graph import ImportGraph
from agent.repository.models import (
    RepositoryMap,
    RepositorySnapshot,
    RepositorySymbol,
    SymbolKind,
)
from agent.repository.ranking import RankingEngine
from agent.repository.symbol_index import SymbolIndex

# Maximum candidate symbols fed to the ranking engine (keeps large repos bounded).
_MAX_CANDIDATES = 2000


def _clamp(v: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, v))


class RepositoryAdvisor:
    """Recommends next exploration/edit targets from repository structure."""

    def __init__(self, ranking_engine: RankingEngine | None = None) -> None:
        self._ranking = ranking_engine or RankingEngine()
        self._impact = ImpactAnalyzer()

    def recommend(
        self,
        objective: str,
        snapshot: RepositorySnapshot,
        *,
        symbol_index: SymbolIndex,
        call_graph: CallGraph | None = None,
        import_graph: ImportGraph | None = None,
        dependency_graph: DependencyGraph | None = None,
        repo_map: RepositoryMap | None = None,
        task_type: str = "",
        strategy: ExplorationStrategy | None = None,
        explored: set[str] | None = None,
        prior_searches: list[str] | None = None,
        focus_files: list[str] | None = None,
        coverage: RepositoryCoverageReport | None = None,
        limit: int = 8,
    ) -> RecommendationSet:
        """Produce ranked recommendations for the current objective."""
        strategy = strategy or ExplorationStrategy.Focused
        explored = explored or set()
        file_tokens = explored_file_tokens(explored)
        symbol_names = explored_symbol_names(explored)

        candidates = symbol_index.all_symbols()[:_MAX_CANDIDATES]
        ranked = self._ranking.rank(
            objective, candidates, task_type=task_type, call_graph=call_graph,
        )
        top_score = ranked[0][1] if ranked and ranked[0][1] > 0 else 1.0

        recs: list[Recommendation] = []
        recs += self._symbol_recs(ranked, top_score, symbol_names, limit)
        recs += self._file_recs(
            ranked, top_score, snapshot, import_graph, call_graph,
            focus_files, file_tokens, coverage, strategy, limit,
        )
        recs += self._test_recs(ranked, snapshot, dependency_graph, file_tokens, limit)
        recs += self._doc_recs(ranked, snapshot, file_tokens, limit)
        if strategy is ExplorationStrategy.EditVerification or task_type.lower() in {
            "edit", "fix", "refactor", "rename",
        }:
            recs += self._edit_recs(
                ranked, snapshot, import_graph, call_graph, symbol_names, limit,
            )

        recs.sort(key=lambda r: r.confidence, reverse=True)
        return RecommendationSet(
            objective=objective,
            strategy=strategy,
            recommendations=tuple(recs),
            metadata={
                "candidates": len(candidates),
                "prior_searches": list(prior_searches or [])[-10:],
            },
        )

    # ── per-category builders ─────────────────────────────────────────────────

    def _symbol_recs(
        self,
        ranked: list[tuple[RepositorySymbol, float]],
        top_score: float,
        explored_symbols: set[str],
        limit: int,
    ) -> list[Recommendation]:
        out: list[Recommendation] = []
        for sym, score in ranked:
            if sym.name.lower() in explored_symbols:
                continue
            if sym.kind is SymbolKind.Function or sym.kind is SymbolKind.Method:
                kind = RecommendationKind.Function
            elif sym.kind is SymbolKind.Class:
                kind = RecommendationKind.Class
            elif sym.kind in (SymbolKind.Module, SymbolKind.Import):
                continue  # modules/imports surface as file/doc recs instead
            else:
                kind = RecommendationKind.Symbol
            out.append(
                Recommendation(
                    kind=kind,
                    target=sym.qualified_name,
                    confidence=round(_clamp(score / top_score), 4),
                    reason=f"top-ranked {sym.kind.value.lower()} for the objective",
                    file_path=sym.file_path,
                    line=sym.line,
                    signals={"rank_score": round(score, 4)},
                )
            )
            if len(out) >= limit:
                break
        return out

    def _file_recs(
        self,
        ranked: list[tuple[RepositorySymbol, float]],
        top_score: float,
        snapshot: RepositorySnapshot,
        import_graph: ImportGraph | None,
        call_graph: CallGraph | None,
        focus_files: list[str] | None,
        file_tokens: set[str],
        coverage: RepositoryCoverageReport | None,
        strategy: ExplorationStrategy,
        limit: int,
    ) -> list[Recommendation]:
        centrality = file_centrality(snapshot, import_graph, call_graph)
        # Best symbol score per file, from the ranking.
        best_by_file: dict[str, float] = {}
        for sym, score in ranked:
            best_by_file[sym.file_path] = max(best_by_file.get(sym.file_path, 0.0), score)

        # Breadth-first: seed from unexplored high-value files even absent a match.
        if strategy is ExplorationStrategy.BreadthFirst and coverage is not None:
            for path in coverage.unexplored_high_value:
                best_by_file.setdefault(path, 0.0)

        scored: list[tuple[str, float]] = []
        for path, sym_score in best_by_file.items():
            if is_explored(path, file_tokens):
                continue
            combined = 0.6 * _clamp(sym_score / top_score) + 0.4 * _clamp(centrality.get(path, 0.0))
            if combined <= 0:
                continue
            scored.append((path, combined))
        scored.sort(key=lambda kv: kv[1], reverse=True)

        out: list[Recommendation] = []
        for path, conf in scored[:limit]:
            out.append(
                Recommendation(
                    kind=RecommendationKind.File,
                    target=path,
                    confidence=round(conf, 4),
                    reason="high relevance + structural centrality; not yet explored",
                    file_path=path,
                    signals={"centrality": centrality.get(path, 0.0)},
                )
            )
        return out

    def _test_recs(
        self,
        ranked: list[tuple[RepositorySymbol, float]],
        snapshot: RepositorySnapshot,
        dependency_graph: DependencyGraph | None,
        file_tokens: set[str],
        limit: int,
    ) -> list[Recommendation]:
        # Modules of the top few non-test targets.
        target_modules: list[str] = []
        for sym, _ in ranked[:5]:
            if not is_test_file(sym.file_path):
                mod = module_of(sym.file_path, snapshot)
                if mod:
                    target_modules.append(mod)
        if not target_modules:
            return []

        dependents: set[str] = set()
        if dependency_graph is not None:
            for mod in target_modules:
                dependents.update(dependency_graph.dependents_of(mod))

        out: list[Recommendation] = []
        for rf in snapshot.files:
            if not is_test_file(rf.file_path) or is_explored(rf.file_path, file_tokens):
                continue
            imports_target = rf.module_name in dependents or any(
                imp.target_module in target_modules for imp in rf.imports
            )
            if imports_target:
                out.append(
                    Recommendation(
                        kind=RecommendationKind.Test,
                        target=rf.file_path,
                        confidence=0.6,
                        reason="test module exercises the current target",
                        file_path=rf.file_path,
                    )
                )
            if len(out) >= limit:
                break
        return out

    def _doc_recs(
        self,
        ranked: list[tuple[RepositorySymbol, float]],
        snapshot: RepositorySnapshot,
        file_tokens: set[str],
        limit: int,
    ) -> list[Recommendation]:
        top_files = list(dict.fromkeys(sym.file_path for sym, _ in ranked[:8]))
        docstrings = {
            rf.file_path: rf
            for rf in snapshot.files
            if any(s.kind is SymbolKind.Module and s.docstring for s in rf.symbols)
        }
        out: list[Recommendation] = []
        for path in top_files:
            if path in docstrings and not is_explored(path, file_tokens):
                out.append(
                    Recommendation(
                        kind=RecommendationKind.Documentation,
                        target=path,
                        confidence=0.4,
                        reason="module docstring documents this relevant file",
                        file_path=path,
                    )
                )
            if len(out) >= max(1, limit // 2):
                break
        return out

    def _edit_recs(
        self,
        ranked: list[tuple[RepositorySymbol, float]],
        snapshot: RepositorySnapshot,
        import_graph: ImportGraph | None,
        call_graph: CallGraph | None,
        explored_symbols: set[str],
        limit: int,
    ) -> list[Recommendation]:
        out: list[Recommendation] = []
        for sym, _score in ranked[:limit]:
            if sym.kind not in (SymbolKind.Function, SymbolKind.Method, SymbolKind.Class):
                continue
            risk = 0.0
            n_callers = 0
            if import_graph is not None and call_graph is not None:
                report = self._impact.analyze(sym, snapshot, import_graph, call_graph)
                risk = report.estimated_risk
                n_callers = len(report.direct_callers)
            out.append(
                Recommendation(
                    kind=RecommendationKind.EditLocation,
                    target=sym.qualified_name,
                    confidence=round(_clamp(0.5 + 0.5 * (1.0 - risk)), 4),
                    reason=(
                        f"likely edit site (risk {risk:.2f}, {n_callers} direct caller(s))"
                    ),
                    file_path=sym.file_path,
                    line=sym.line,
                    signals={"risk": risk, "direct_callers": n_callers},
                )
            )
            if len(out) >= max(1, limit // 2):
                break
        return out

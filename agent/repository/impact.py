"""ImpactAnalyzer: estimate the blast radius of modifying a symbol."""

from __future__ import annotations

from agent.repository.call_graph import CallGraph
from agent.repository.import_graph import ImportGraph
from agent.repository.models import ImpactReport, RepositorySnapshot, RepositorySymbol


class ImpactAnalyzer:
    """Produces an :class:`ImpactReport` for a given :class:`RepositorySymbol`.

    Algorithm
    ---------
    1. ``direct_callers``     — from the call graph (depth 1).
    2. ``transitive_callers`` — BFS up to 2 additional hops (total depth 3).
    3. ``affected_imports``   — modules that import the symbol's containing module.
    4. ``affected_files``     — files that call or import the symbol.
    5. ``estimated_risk``     — heuristic: callers × 0.10 + affected imports × 0.05,
                                 capped at 1.0; +0.2 if the symbol is public API.
    """

    def analyze(
        self,
        symbol: RepositorySymbol,
        snapshot: RepositorySnapshot,
        import_graph: ImportGraph,
        call_graph: CallGraph,
        *,
        correlation_id: str = "",
    ) -> ImpactReport:
        # 1. Direct callers
        direct_callers_list = call_graph.callers_of(symbol.name)
        direct_callers = tuple(direct_callers_list)

        # 2. Transitive callers (BFS, up to 2 more hops)
        all_callers: set[str] = set(direct_callers)
        frontier: set[str] = set(direct_callers)
        for _ in range(2):
            next_frontier: set[str] = set()
            for caller in frontier:
                caller_short = caller.split(".")[-1]
                for c in call_graph.callers_of(caller_short):
                    if c not in all_callers:
                        all_callers.add(c)
                        next_frontier.add(c)
            frontier = next_frontier

        transitive_callers = tuple(sorted(all_callers - set(direct_callers)))

        # 3. Affected imports (modules that import the symbol's module)
        module_name = self._module_for(symbol.file_path, snapshot)
        affected_imports = tuple(sorted(set(import_graph.incoming(module_name))))

        # 4. Affected files: files that call or import the symbol
        affected_files_set: set[str] = set()
        for rf in snapshot.files:
            for ce in rf.call_edges:
                if ce.callee_name == symbol.name:
                    affected_files_set.add(rf.file_path)
            for ie in rf.imports:
                if symbol.name in ie.names:
                    affected_files_set.add(rf.file_path)

        # 5. Risk score
        risk = min(1.0, len(direct_callers) * 0.10 + len(affected_imports) * 0.05)
        if symbol.is_public:
            risk = min(1.0, risk + 0.20)

        return ImpactReport(
            correlation_id=correlation_id,
            symbol_id=symbol.symbol_id,
            symbol_name=symbol.name,
            affected_files=tuple(sorted(affected_files_set)),
            direct_callers=direct_callers,
            transitive_callers=transitive_callers,
            affected_imports=affected_imports,
            estimated_risk=round(risk, 4),
            is_public_api_change=symbol.is_public,
        )

    def _module_for(self, file_path: str, snapshot: RepositorySnapshot) -> str:
        for rf in snapshot.files:
            if rf.file_path == file_path:
                return rf.module_name
        return ""

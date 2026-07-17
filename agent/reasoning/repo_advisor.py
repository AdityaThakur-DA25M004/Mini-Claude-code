"""Bridge: Repository Intelligence 2.0 → the reasoning loop.

The static advisor (:mod:`agent.repository.advisor`) speaks in frozen Pydantic
models; the reasoning loop speaks in plain JSON-friendly dicts. This thin adapter
converts between them and decides *when* to consult the advisor.

It is doubly gated — it does nothing unless ``enable_reasoning_loop`` **and**
``enable_repository_advisor`` are set — and it is a no-op when no repository
snapshot has been parsed yet, so the Repository Advisor never forces a parse or
changes the default loop. Everything is defensive: an advisory hiccup must never
break the core loop.
"""

from __future__ import annotations

from typing import Any

from agent.state import AgentState
from config import settings
from utils.logger import get_logger

logger = get_logger(__name__)


def enabled() -> bool:
    """True when both the reasoning loop and the advisor are switched on."""
    return bool(
        getattr(settings, "enable_reasoning_loop", False)
        and getattr(settings, "enable_repository_advisor", False)
    )


def _current_task_kind(task_graph: dict[str, Any]) -> str:
    """Kind of the first open task (drives strategy selection); default explore."""
    from agent.reasoning.models import TERMINAL_STATUSES

    for t in task_graph.get("tasks", []):
        if t.get("status") not in TERMINAL_STATUSES:
            return str(t.get("kind") or "explore")
    return "explore"


def _rec_to_dict(rec: Any) -> dict[str, Any]:
    return {
        "kind": rec.kind.value,
        "target": rec.target,
        "confidence": rec.confidence,
        "reason": rec.reason,
        "file_path": rec.file_path,
        "line": rec.line,
        "signals": dict(rec.signals),
    }


def _coverage_to_dict(cov: Any) -> dict[str, Any]:
    return {
        "repository_coverage": cov.repository_coverage,
        "explored_coverage": cov.explored_coverage,
        "total_files": cov.total_files,
        "explored_files": cov.explored_files,
        "unexplored_high_value": list(cov.unexplored_high_value),
        "understanding_sufficient": cov.understanding_sufficient,
        "subsystems": [
            {"name": s.name, "coverage": s.coverage, "confidence": s.confidence}
            for s in cov.subsystems
        ],
    }


def advise(state: AgentState, *, goal: str = "") -> dict[str, Any]:
    """Return advisory state updates, or ``{}`` when unavailable/disabled.

    Keys: ``repo_recommendations`` (list of dicts) and ``repo_coverage`` (dict).
    Safe to call unconditionally; it self-gates.
    """
    if not enabled():
        return {}
    try:
        from agent.reasoning import evidence as evidence_mod
        from agent.repository.manager import get_repository_manager

        mgr = get_repository_manager()
        if not mgr.has_snapshot():
            return {}

        task_graph = state.get("task_graph", {}) or {}
        objective = task_graph.get("next_objective") or goal or ""
        if not objective:
            return {}
        task_type = _current_task_kind(task_graph)

        explored = evidence_mod.explored_set(state.get("evidence_graph"))
        prior_searches = list(state.get("semantic_keys", []) or [])
        focus_files = (state.get("reasoning", {}) or {}).get("focus", {}).get("files")

        rec_set = mgr.recommend(
            objective,
            task_type=task_type,
            explored=explored,
            prior_searches=prior_searches,
            focus_files=focus_files,
            limit=8,
        )
        coverage = mgr.coverage(explored)

        recs = [_rec_to_dict(r) for r in rec_set.recommendations]
        logger.info(
            "repo_advisor",
            objective=objective[:80],
            strategy=rec_set.strategy.value,
            recommendations=len(recs),
            coverage=coverage.repository_coverage,
        )
        return {
            "repo_recommendations": recs,
            "repo_coverage": _coverage_to_dict(coverage),
        }
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning("repo_advisor_failed", error=str(exc))
        return {}


def understanding_sufficient(state: AgentState) -> bool:
    """True when the advisor judges enough of the repo has been understood."""
    return bool((state.get("repo_coverage", {}) or {}).get("understanding_sufficient"))

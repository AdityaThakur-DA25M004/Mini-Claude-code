"""Reflection node (Goal 8) and adaptive-termination predicates (Goal 9).

Observation and reflection are different concerns: Observe extracts *evidence*;
Reflection evaluates *strategy*. This lightweight, deterministic node runs after
``observe`` and asks:

* Was the previous strategy effective?
* Did we choose the correct tool?
* Should planning change (replan)?
* Are we stuck?
* Is there a cheaper strategy?
* Is enough evidence available?

It nudges confidence and records a ``reflection`` dict + gap-driven retrieval
hints, then emits one Historian ``IterationCompleted`` event for the iteration.
It must stay cheap — no LLM, no I/O beyond the (defensive) event publish.

The termination predicates power adaptive stopping in
:func:`agent.loop.should_iterate` when the reasoning loop is enabled.
"""

from __future__ import annotations

from typing import Any

from agent.reasoning import confidence as confidence_mod
from agent.reasoning import effectiveness as effectiveness_mod
from agent.reasoning import planner as planner_mod
from agent.reasoning import retrieval as retrieval_mod
from agent.reasoning import telemetry
from agent.reasoning.models import clamp
from agent.state import AgentState
from config import settings
from utils.logger import get_logger
from utils.telemetry import span

logger = get_logger(__name__)


def _reviewer_clean(observations: list[dict[str, Any]]) -> bool:
    """True when a recent review observation reported no remaining issues."""
    for obs in reversed(observations[-5:]):
        if "review" in str(obs.get("tool", "")).lower():
            text = str(obs.get("content", "")).lower()
            return any(p in text for p in ("no issues", "looks good", "lgtm", "0 issues", "no problems"))
    return False


def reflect_on(state: AgentState) -> dict[str, Any]:
    """Pure strategy evaluation → a ``reflection`` dict (no state mutation)."""
    analysis = state.get("reasoning", {}) or {}
    effectiveness = state.get("tool_effectiveness", {}) or {}
    task_graph = state.get("task_graph", {}) or {}
    conf = state.get("confidence", {}) or {}

    effective = bool(analysis.get("learned")) and not analysis.get("redundant")
    correct_tool = not effectiveness_mod.low_value_tools(effectiveness)
    should_replan = (not analysis.get("plan_still_valid")) or any(
        t.get("attempts", 0) >= 3 for t in task_graph.get("tasks", [])
    )
    trend = confidence_mod.trend_direction(conf)
    stuck = trend == "falling" and analysis.get("needs_more_evidence", False)
    cheaper_available = bool(effectiveness_mod.low_value_tools(effectiveness))
    enough_evidence = (
        not analysis.get("needs_more_evidence", False)
        and confidence_mod.is_confident(conf, settings.reasoning_confidence_threshold)
    )

    notes_parts = []
    if not effective:
        notes_parts.append("last step added little")
    if should_replan:
        notes_parts.append("replan advised")
    if stuck:
        notes_parts.append("confidence falling")
    if cheaper_available:
        notes_parts.append("prefer higher-value tools")
    notes = "; ".join(notes_parts) or "on track"

    # Small confidence nudge from strategy quality (kept within analysis' bounds).
    reflection_delta = 0.05 if effective else (-0.05 if stuck else 0.0)

    return {
        "effective": effective,
        "correct_tool": correct_tool,
        "should_replan": should_replan,
        "stuck": stuck,
        "cheaper_available": cheaper_available,
        "enough_evidence": enough_evidence,
        "trend": trend,
        "reflection_delta": reflection_delta,
        "notes": notes,
    }


@span("reflect")
def reflect(state: AgentState) -> dict[str, Any]:
    """Reflection graph node.

    No-op when the reasoning loop is disabled (keeps the graph output identical to
    the pre-reasoning behavior). When enabled: evaluate strategy, nudge
    confidence, compute retrieval hints, append the reasoning trace, and publish
    the iteration's Historian event.
    """
    if not getattr(settings, "enable_reasoning_loop", False):
        return {}

    reflection = reflect_on(state)

    # Apply the reflection confidence nudge on top of the observation delta.
    conf = dict(state.get("confidence", {}) or {})
    if conf and reflection["reflection_delta"]:
        conf["overall"] = round(clamp(float(conf.get("overall", 0.0)) + reflection["reflection_delta"]), 4)

    analysis = state.get("reasoning", {}) or {}
    evidence = state.get("evidence", {}) or {}
    hints = retrieval_mod.derive_hints(analysis, evidence)

    # One telemetry event per iteration, carrying the whole reasoning snapshot.
    snapshot = telemetry.build_snapshot(
        state.get("iterations", 0),
        observation=analysis,
        plan=state.get("task_graph", {}) or {},
        confidence=conf,
        evidence=evidence,
        tool_effectiveness=state.get("tool_effectiveness", {}) or {},
        reflection=reflection,
    )
    trace = telemetry.append_trace(list(state.get("reasoning_trace", []) or []), snapshot)
    telemetry.publish_iteration(str(state.get("session_id", "")), snapshot)

    logger.info("node_reflect", stuck=reflection["stuck"], replan=reflection["should_replan"])

    out: dict[str, Any] = {
        "reflection": reflection,
        "retrieval_hints": hints,
        "reasoning_trace": trace,
    }
    if conf:
        out["confidence"] = conf
    return out


# ── Adaptive termination predicates (Goal 9) ──────────────────────────────────

def tasks_complete(state: AgentState) -> bool:
    return planner_mod.all_complete(state.get("task_graph"))


def confident(state: AgentState) -> bool:
    return confidence_mod.is_confident(
        state.get("confidence", {}) or {}, settings.reasoning_confidence_threshold
    )


def sufficient_evidence(state: AgentState) -> bool:
    reflection = state.get("reflection", {}) or {}
    return bool(reflection.get("enough_evidence"))


def reviewer_clean(state: AgentState) -> bool:
    return _reviewer_clean(state.get("observations", []) or [])


def understanding_sufficient(state: AgentState) -> bool:
    """True when the Repository Advisor judged repo understanding sufficient.

    Read from plain state (``repo_coverage``) so reflection stays decoupled from
    :mod:`agent.repository`; it is populated only when the advisor is enabled.
    """
    return bool((state.get("repo_coverage", {}) or {}).get("understanding_sufficient"))


def should_stop_adaptively(state: AgentState) -> str | None:
    """Return a stop reason string if adaptive signals say we can stop, else None.

    Conservative by design: only stops early on a *strong* combined signal so we
    save iterations without truncating genuine work. When confidence is low we
    return None (continue), which routes back to the model — it may still choose
    to answer, so low confidence never forces premature termination.
    """
    if tasks_complete(state) and confident(state) and reviewer_clean(state):
        return "confident_complete"
    if sufficient_evidence(state) and tasks_complete(state):
        return "sufficient_evidence"
    # Repository Intelligence 2.0: enough of the repo is understood *and* we are
    # otherwise confident with no open tasks — reinforce (never independently
    # forces a stop while confidence is low).
    if understanding_sufficient(state) and confident(state) and tasks_complete(state):
        return "repository_understood"
    return None

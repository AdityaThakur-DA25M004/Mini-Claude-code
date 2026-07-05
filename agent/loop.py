"""Iterative reasoning loop primitives (Observe -> Think -> Act -> Observe).

This module upgrades the original one-shot ``Plan -> Execute -> Finish`` flow
into a true iterative loop in the spirit of Claude Code / Codex CLI / OpenHands,
while *reusing* the existing ``call_model`` (Think/Act) and ``call_tools`` (Act)
nodes from :mod:`agent.nodes`.

The cycle is:

    Think   (call_model)  -- the LLM reasons over the running plan + observations
      |                      and either requests a tool or answers.
      v
    Act     (call_tools)  -- execute the requested tool(s).
      |
      v
    Observe (this module) -- fold tool results into structured observations,
      |                      revise the incremental plan, and count the cycle.
      v
    (loop back to Think, unless a stopping condition fires)

Design goals:

* **Backwards compatible** — every field it reads from :class:`AgentState` has a
  safe default, so ``graph.invoke({"messages": [...]})`` keeps working. With no
  tool calls the loop never runs and behavior is identical to before.
* **Incremental planning** — the plan is *not* produced once up front. Each
  Observe step appends a step record, so the plan grows and can be revised as
  the model learns from tool outputs.
* **Bounded** — three independent guards prevent infinite loops:
  iteration cap, tool-round cap, and stagnation (repeated identical actions).
"""

from __future__ import annotations

import json
from typing import Any

from agent.state import AgentState
from config import settings
from utils.logger import get_logger
from utils.telemetry import span

logger = get_logger(__name__)


# ── Stop reasons (stable strings for observability / tests) ────────────────────
STOP_MAX_ITERATIONS = "max_iterations"
STOP_MAX_TOOL_ROUNDS = "max_tool_rounds"
STOP_MAX_CORRECTIONS = "max_corrections"
STOP_STAGNATION = "stagnation"
STOP_SEMANTIC_STAGNATION = "semantic_stagnation"  # different actions, same failing strategy
STOP_ADAPTIVE = "adaptive"  # confidence/evidence/tasks say we can stop (Goal 9)
STOP_CONFIDENT = "model_finished"  # model answered without requesting tools


def loop_limits() -> dict[str, int]:
    """Return the configured iteration limits (single source of truth)."""
    return {
        "max_iterations": int(getattr(settings, "max_iterations", 25)),
        "max_tool_rounds": int(getattr(settings, "max_tool_rounds", 12)),
        "max_corrections": int(getattr(settings, "max_corrections", 3)),
        "max_repeated_actions": int(getattr(settings, "max_repeated_actions", 3)),
    }


def _message_role(message: Any) -> str:
    if isinstance(message, dict):
        return str(message.get("role") or message.get("type") or "")
    return str(getattr(message, "type", "") or getattr(message, "role", ""))


def _message_content(message: Any) -> str:
    if isinstance(message, dict):
        return str(message.get("content", ""))
    return str(getattr(message, "content", ""))


def _tool_name(message: Any) -> str:
    if isinstance(message, dict):
        return str(message.get("name", "") or "")
    return str(getattr(message, "name", "") or "")


def action_signature(tool_calls: list[dict[str, Any]]) -> str:
    """Stable signature of a set of tool calls, for stagnation detection.

    Two rounds that request the *same tools with the same arguments* produce the
    same signature, which lets us detect a model that is spinning without making
    progress.
    """
    parts = []
    for call in tool_calls or []:
        name = call.get("name") if isinstance(call, dict) else getattr(call, "name", "")
        args = call.get("args", {}) if isinstance(call, dict) else getattr(call, "args", {})
        try:
            args_repr = json.dumps(args, sort_keys=True, default=str)
        except Exception:  # pragma: no cover - defensive
            args_repr = str(args)
        parts.append(f"{name}:{args_repr}")
    return "|".join(sorted(parts))


def _last_ai_tool_calls(messages: list[Any]) -> list[dict[str, Any]]:
    """Return the tool_calls of the most recent assistant message, if any."""
    for message in reversed(messages):
        role = _message_role(message)
        if role == "tool":
            continue
        calls = getattr(message, "tool_calls", None)
        if isinstance(message, dict):
            calls = message.get("tool_calls")
        if calls:
            return list(calls)
        # Stop at the first non-tool message (the assistant turn that ran tools).
        if role in ("ai", "assistant"):
            return list(calls or [])
    return []


def _new_tool_observations(messages: list[Any], seen: int) -> list[dict[str, Any]]:
    """Collect tool messages appended since the previous observe pass.

    ``seen`` is how many messages had already been observed. Anything newer that
    is a tool message becomes a fresh observation.
    """
    observations: list[dict[str, Any]] = []
    for message in messages[seen:]:
        if _message_role(message) == "tool":
            content = _message_content(message)
            observations.append(
                {
                    "tool": _tool_name(message),
                    "content": content,
                    "ok": not content.lstrip().lower().startswith("error"),
                    "chars": len(content),
                }
            )
    return observations


def _revise_plan(
    plan: dict[str, Any],
    iteration: int,
    tool_calls: list[dict[str, Any]],
    observations: list[dict[str, Any]],
) -> dict[str, Any]:
    """Incrementally revise the running plan with the latest cycle.

    Planning is *incremental*: rather than committing to a full plan up front,
    each cycle appends the action taken and what was observed, and marks the
    plan's status. This trace is what makes the loop's reasoning inspectable and
    what the model is prompted to consult before choosing its next action.
    """
    revised = dict(plan) if plan else {}
    revised.setdefault("goal", plan.get("goal", "") if plan else "")
    steps = list(revised.get("steps", []))
    steps.append(
        {
            "iteration": iteration,
            "actions": [
                (c.get("name") if isinstance(c, dict) else getattr(c, "name", ""))
                for c in tool_calls
            ],
            "observed": [
                {"tool": o["tool"], "ok": o["ok"], "chars": o["chars"]}
                for o in observations
            ],
            "any_error": any(not o["ok"] for o in observations),
        }
    )
    revised["steps"] = steps
    revised["status"] = "revising" if observations else "acting"
    return revised


@span("observe")
def observe(state: AgentState) -> dict[str, Any]:
    """Observe node: fold tool outputs into observations and revise the plan.

    This is the "Observe" phase of the cycle. It runs *after* ``call_tools`` and
    *before* the next ``call_model`` (Think), turning raw tool results into
    structured observations and an updated incremental plan, and advancing the
    iteration counter. It never fabricates messages, so streaming and the
    existing message contract are untouched.
    """
    messages = state.get("messages", [])
    iterations = state.get("iterations", 0) + 1

    prev_observations = state.get("observations", []) or []
    seen = int(state.get("_observed_message_count", 0) or 0)
    fresh = _new_tool_observations(messages, seen)

    tool_calls = _last_ai_tool_calls(messages)
    base_plan = dict(state.get("plan", {}) or {})
    if not base_plan.get("goal"):
        for message in messages:
            if _message_role(message) == "user":
                base_plan["goal"] = _message_content(message)[:500]
                break
    plan = _revise_plan(base_plan, iterations, tool_calls, fresh)

    signatures = list(state.get("action_signatures", []) or [])
    sig = action_signature(tool_calls)
    if sig:
        signatures.append(sig)

    logger.info(
        "node_observe",
        iteration=iterations,
        new_observations=len(fresh),
        actions=len(tool_calls),
    )

    updates: dict[str, Any] = {
        "iterations": iterations,
        "observations": [*prev_observations, *fresh],
        "plan": plan,
        "action_signatures": signatures,
        "_observed_message_count": len(messages),
    }

    # Reasoning-aware enrichment (Iterative Agent Loop evolution). Gated by the
    # flag so the default path returns exactly the keys above. Fully defensive:
    # a reasoning hiccup must never break the core loop.
    if getattr(settings, "enable_reasoning_loop", False):
        try:
            updates.update(
                _reasoning_enrichment(state, fresh, tool_calls, plan, iterations)
            )
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning("reasoning_enrichment_failed", error=str(exc))

    return updates


def _reasoning_enrichment(
    state: AgentState,
    fresh: list[dict[str, Any]],
    tool_calls: list[dict[str, Any]],
    plan: dict[str, Any],
    iterations: int,
) -> dict[str, Any]:
    """Run the deterministic reasoning pipeline for one Observe step.

    Sequenced so each stage builds on the last: analyze → confidence/evidence →
    evidence graph → tool effectiveness → planner → semantic-stagnation keys.
    See :mod:`agent.reasoning` for the per-goal component breakdown.
    """
    import time

    from agent.reasoning import (
        confidence as confidence_mod,
    )
    from agent.reasoning import (
        effectiveness as effectiveness_mod,
    )
    from agent.reasoning import (
        evidence as evidence_mod,
    )
    from agent.reasoning import (
        observation as observation_mod,
    )
    from agent.reasoning import (
        planner as planner_mod,
    )
    from agent.reasoning import (
        stagnation as stagnation_mod,
    )

    prior_focus = (state.get("reasoning", {}) or {}).get("focus")
    explored_before = evidence_mod.explored_set(state.get("evidence_graph"))

    analysis = observation_mod.analyze(
        fresh, prior_focus=prior_focus, explored=explored_before
    )
    conf, ev = confidence_mod.update(
        state.get("confidence"), state.get("evidence"), analysis, now=time.time()
    )
    egraph = evidence_mod.update(state.get("evidence_graph"), analysis, iteration=iterations)
    eff = effectiveness_mod.record(state.get("tool_effectiveness"), fresh, analysis)

    goal = plan.get("goal", "")

    # Repository Intelligence 2.0: consult the advisor *before* planning so its
    # ranked, structure-aware recommendations can seed the task graph. Fully
    # self-gating and defensive — returns {} unless the advisor is enabled and a
    # repository snapshot exists.
    advice: dict[str, Any] = {}
    try:
        from agent.reasoning import repo_advisor as repo_advisor_mod

        advice = repo_advisor_mod.advise(state, goal=goal)
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning("repo_advisor_bridge_failed", error=str(exc))

    task_graph = planner_mod.ingest(
        state.get("task_graph"),
        analysis,
        goal=goal,
        explored=evidence_mod.explored_set(egraph),
        confidence_overall=float(conf.get("overall", 0.0)),
        recommendations=advice.get("repo_recommendations"),
    )

    semantic_keys = stagnation_mod.push(
        state.get("semantic_keys"), tool_calls, produced_evidence=bool(analysis.get("learned"))
    )

    updates: dict[str, Any] = {
        "reasoning": analysis,
        "confidence": conf,
        "evidence": ev,
        "evidence_graph": egraph,
        "tool_effectiveness": eff,
        "task_graph": task_graph,
        "semantic_keys": semantic_keys,
    }
    updates.update(advice)  # repo_recommendations / repo_coverage when available
    return updates


def _stagnating(signatures: list[str], limit: int) -> bool:
    """True when the most recent action signature repeats ``limit`` times."""
    if limit <= 0 or len(signatures) < limit:
        return False
    last = signatures[-1]
    if not last:
        return False
    return all(s == last for s in signatures[-limit:])


def should_iterate(state: AgentState) -> str:
    """Router after Observe: continue the loop or stop.

    Layered stopping conditions (any one ends the loop):

    * ``max_iterations`` — hard ceiling on Observe->Think->Act cycles.
    * ``max_tool_rounds`` — hard ceiling on tool-call rounds.
    * ``max_corrections`` — existing self-correction retry cap.
    * stagnation — the same tool call repeated ``max_repeated_actions`` times.

    Otherwise it routes back to ``model`` (Think) so the LLM can inspect the new
    observations, revise its plan, and choose the next action or terminate.
    """
    limits = loop_limits()

    if state.get("iterations", 0) >= limits["max_iterations"]:
        logger.warning("loop_stop", reason=STOP_MAX_ITERATIONS, iterations=state.get("iterations"))
        return "end"
    if state.get("tool_rounds", 0) >= limits["max_tool_rounds"]:
        logger.warning("loop_stop", reason=STOP_MAX_TOOL_ROUNDS, rounds=state.get("tool_rounds"))
        return "end"
    if state.get("correction_count", 0) >= limits["max_corrections"]:
        logger.warning("loop_stop", reason=STOP_MAX_CORRECTIONS)
        return "end"
    if _stagnating(state.get("action_signatures", []) or [], limits["max_repeated_actions"]):
        logger.warning("loop_stop", reason=STOP_STAGNATION)
        return "end"

    # Reasoning-aware adaptive termination + semantic stagnation (Goal 5, 9).
    # Additive: only consulted when the reasoning loop is enabled, so the base
    # guards above remain the sole authority in the default path.
    if getattr(settings, "enable_reasoning_loop", False):
        try:
            if _semantically_stuck(state):
                logger.warning("loop_stop", reason=STOP_SEMANTIC_STAGNATION)
                return "end"
            from agent.reasoning import reflection as reflection_mod

            if reflection_mod.should_stop_adaptively(state) is not None:
                logger.info("loop_stop", reason=STOP_ADAPTIVE)
                return "end"
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning("adaptive_termination_failed", error=str(exc))

    return "continue"


def _semantically_stuck(state: AgentState) -> bool:
    """Semantic stagnation guard (Goal 5), reusing the reasoning component."""
    from agent.reasoning import stagnation as stagnation_mod

    limit = int(getattr(settings, "max_semantic_repeats", 3))
    return stagnation_mod.is_semantically_stuck(state.get("semantic_keys"), limit)


@span("finalize")
def finalize(state: AgentState) -> dict[str, Any]:
    """Terminal node: record why the loop stopped. Adds no messages.

    Both exit paths (model answered confidently, or a guard fired) route through
    here so the returned state always carries a ``stop_reason`` and ``finished``
    flag for observability, without touching the message list that callers read.
    """
    reason = stop_reason(state)
    logger.info("loop_finalized", stop_reason=reason, iterations=state.get("iterations", 0))
    return {"finished": True, "stop_reason": reason}


def stop_reason(state: AgentState) -> str:
    """Classify why the loop would stop *now* (for reporting; pure function)."""
    limits = loop_limits()
    if state.get("iterations", 0) >= limits["max_iterations"]:
        return STOP_MAX_ITERATIONS
    if state.get("tool_rounds", 0) >= limits["max_tool_rounds"]:
        return STOP_MAX_TOOL_ROUNDS
    if state.get("correction_count", 0) >= limits["max_corrections"]:
        return STOP_MAX_CORRECTIONS
    if _stagnating(state.get("action_signatures", []) or [], limits["max_repeated_actions"]):
        return STOP_STAGNATION
    if getattr(settings, "enable_reasoning_loop", False):
        try:
            if _semantically_stuck(state):
                return STOP_SEMANTIC_STAGNATION
            from agent.reasoning import reflection as reflection_mod

            if reflection_mod.should_stop_adaptively(state) is not None:
                return STOP_ADAPTIVE
        except Exception:  # pragma: no cover - defensive
            pass
    return STOP_CONFIDENT

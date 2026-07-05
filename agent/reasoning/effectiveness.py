"""Tool effectiveness tracking (Goal 4).

Distinguishes a *successful* tool execution (it ran without error) from a
*useful* one (it produced evidence that advanced the goal). Per tool we track
usefulness, latency, evidence produced, and repeated failures, so the loop can
avoid re-invoking low-value tools and the planner can prefer historically useful
tools during the same execution.

Latency accounting mirrors :class:`agent.tools.metrics.ToolMetricsCollector`;
this component adds the *usefulness* dimension that raw invocation/failure counts
lack, and operates on plain state dicts so it composes with the reasoning loop.
"""

from __future__ import annotations

from typing import Any


def _blank() -> dict[str, Any]:
    return {
        "invocations": 0,
        "useful": 0,
        "failures": 0,
        "consecutive_failures": 0,
        "evidence_count": 0,
        "total_latency_ms": 0.0,
        "avg_usefulness": 0.0,
    }


def record(
    effectiveness: dict[str, Any] | None,
    observations: list[dict[str, Any]],
    analysis: dict[str, Any],
    *,
    latency_ms: float = 0.0,
) -> dict[str, Any]:
    """Fold one Act→Observe round into per-tool effectiveness stats.

    A tool observation counts as *useful* when it was ``ok`` and the round as a
    whole yielded new findings (``analysis.learned``). Latency is attributed
    evenly across the tools that ran this round.
    """
    stats = {k: dict(v) for k, v in (effectiveness or {}).items()}
    produced_evidence = bool(analysis.get("learned"))
    per_tool_latency = latency_ms / max(1, len(observations)) if observations else 0.0

    for obs in observations:
        name = str(obs.get("tool", "unknown"))
        s = stats.get(name) or _blank()
        s["invocations"] += 1
        s["total_latency_ms"] = round(s["total_latency_ms"] + per_tool_latency, 3)
        ok = bool(obs.get("ok", True))
        if not ok:
            s["failures"] += 1
            s["consecutive_failures"] += 1
        else:
            s["consecutive_failures"] = 0
            if produced_evidence:
                s["useful"] += 1
                s["evidence_count"] += 1
        s["avg_usefulness"] = round(s["useful"] / s["invocations"], 4) if s["invocations"] else 0.0
        stats[name] = s
    return stats


def is_low_value(effectiveness: dict[str, Any], tool_name: str, *, min_invocations: int = 3) -> bool:
    """True when a tool has been tried enough and rarely produces value."""
    s = (effectiveness or {}).get(tool_name)
    if not s or s.get("invocations", 0) < min_invocations:
        return False
    return bool(s.get("avg_usefulness", 0.0) < 0.2 or s.get("consecutive_failures", 0) >= 3)


def rank_tools(effectiveness: dict[str, Any]) -> list[str]:
    """Tool names ordered by historical usefulness (most useful first)."""
    items = (effectiveness or {}).items()
    return [
        name
        for name, s in sorted(
            items,
            key=lambda kv: (kv[1].get("avg_usefulness", 0.0), -kv[1].get("failures", 0)),
            reverse=True,
        )
    ]


def low_value_tools(effectiveness: dict[str, Any]) -> list[str]:
    """All tools currently judged low value (for planner hints / prompts)."""
    return [name for name in (effectiveness or {}) if is_low_value(effectiveness, name)]

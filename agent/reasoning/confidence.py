"""Confidence and evidence tracking (Goal 3).

Maintains, in :class:`agent.state.AgentState`:

* ``confidence.overall`` — a single scalar in ``[0, 1]``
* ``confidence.per_task`` — confidence per planner task id
* ``confidence.trend`` — the recent sequence of overall values
* ``evidence.collected`` / ``evidence.missing`` — supporting vs. still-needed evidence

Confidence is updated after every observation from the observation analysis
(Goal 1) and is consumed by adaptive termination (Goal 9). Pure/deterministic.
"""

from __future__ import annotations

from typing import Any

from agent.reasoning.models import clamp, empty_confidence, empty_evidence

_TREND_WINDOW = 10


def update(
    confidence: dict[str, Any] | None,
    evidence: dict[str, Any] | None,
    analysis: dict[str, Any],
    *,
    now: float,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Fold one observation analysis into confidence + evidence records."""
    conf = dict(confidence or empty_confidence())
    ev = {
        "collected": list((evidence or {}).get("collected", [])),
        "missing": list((evidence or {}).get("missing", [])),
    } if evidence else empty_evidence()

    prev = float(conf.get("overall", 0.0))
    new_overall = clamp(prev + float(analysis.get("confidence_delta", 0.0)))
    conf["overall"] = round(new_overall, 4)
    trend = list(conf.get("trend", []))
    trend.append(conf["overall"])
    conf["trend"] = trend[-_TREND_WINDOW:]
    conf["updated_at"] = now

    # Evidence: each new finding is collected evidence; invalidated leads become
    # (or remain) missing evidence to chase.
    for item in analysis.get("learned", []):
        if item not in ev["collected"]:
            ev["collected"].append(item)
    if analysis.get("needs_more_evidence"):
        for item in analysis.get("invalidated_assumptions", []) or ["additional evidence required"]:
            if item not in ev["missing"]:
                ev["missing"].append(item)
    else:
        # Enough evidence arrived this round — clear stale "missing" entries.
        ev["missing"] = []

    # Keep the lists bounded.
    ev["collected"] = ev["collected"][-50:]
    ev["missing"] = ev["missing"][-20:]
    return conf, ev


def set_task_confidence(confidence: dict[str, Any], task_id: str, value: float) -> dict[str, Any]:
    """Record per-task confidence (Goal 3)."""
    conf = dict(confidence or empty_confidence())
    per_task = dict(conf.get("per_task", {}))
    per_task[task_id] = round(clamp(value), 4)
    conf["per_task"] = per_task
    return conf


def trend_direction(confidence: dict[str, Any]) -> str:
    """Classify the confidence trend as ``rising`` / ``falling`` / ``flat``."""
    trend = list((confidence or {}).get("trend", []))
    if len(trend) < 2:
        return "flat"
    delta = trend[-1] - trend[0]
    if delta > 0.05:
        return "rising"
    if delta < -0.05:
        return "falling"
    return "flat"


def is_confident(confidence: dict[str, Any], threshold: float) -> bool:
    """True when overall confidence meets the configured threshold."""
    return float((confidence or {}).get("overall", 0.0)) >= threshold

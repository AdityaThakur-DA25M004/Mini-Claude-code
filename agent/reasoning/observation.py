"""Intelligent observation analysis (Goal 1).

Turns raw tool results into a *reasoning-aware* view: what was learned, which
assumptions were invalidated or strengthened, whether more evidence is needed,
whether the plan still looks valid, which files/symbols now deserve attention,
and how confidence should move.

All heuristics are deterministic (no LLM, no I/O) so the analysis is cheap and
offline-testable — matching the ``ReflectionEngine`` philosophy in the planner.
"""

from __future__ import annotations

import re
from typing import Any

from agent.reasoning.models import clamp

# Signals that a tool produced no useful information.
_EMPTY_SIGNALS = (
    "no matches",
    "not found",
    "no results",
    "no repository index",
    "0 results",
    "does not exist",
    "empty",
)
_ERROR_PREFIXES = ("error", "traceback", "exception")

# Lightweight structural extractors.
_FILE_RE = re.compile(r"[\w./\\-]+\.(?:py|md|txt|toml|cfg|ini|json|yaml|yml|js|ts)\b")
_FUNC_RE = re.compile(r"\bdef\s+([A-Za-z_]\w*)")
_CLASS_RE = re.compile(r"\bclass\s+([A-Za-z_]\w*)")
_FAIL_SIGNALS = ("failed", "assertionerror", "rolled_back\": true", "passed\": false")


def _is_empty(content: str) -> bool:
    low = content.strip().lower()
    if not low:
        return True
    return any(sig in low for sig in _EMPTY_SIGNALS)


def _is_error(content: str) -> bool:
    low = content.strip().lower()
    return low.startswith(_ERROR_PREFIXES)


def _extract_focus(content: str) -> dict[str, list[str]]:
    files = sorted(set(_FILE_RE.findall(content)))[:8]
    funcs = sorted(set(_FUNC_RE.findall(content)))[:8]
    classes = sorted(set(_CLASS_RE.findall(content)))[:8]
    return {"files": files, "functions": funcs, "classes": classes}


def analyze(
    fresh_observations: list[dict[str, Any]],
    *,
    prior_focus: dict[str, list[str]] | None = None,
    explored: set[str] | None = None,
) -> dict[str, Any]:
    """Produce a reasoning-aware analysis of the newest observations.

    ``prior_focus`` is the focus computed on the previous iteration (used to
    detect strengthened assumptions); ``explored`` is the set of evidence node
    ids already explored (used to detect redundant reads).
    """
    prior_focus = prior_focus or {"files": [], "functions": [], "classes": []}
    explored = explored or set()

    learned: list[str] = []
    invalidated: list[str] = []
    strengthened: list[str] = []
    focus: dict[str, list[str]] = {"files": [], "functions": [], "classes": []}
    delta = 0.0
    any_error = False
    any_empty = False
    any_redundant = False

    prior_all = {v for vals in prior_focus.values() for v in vals}

    for obs in fresh_observations:
        content = str(obs.get("content", ""))
        tool = str(obs.get("tool", ""))
        if _is_error(content) or not obs.get("ok", True):
            any_error = True
            delta -= 0.15
            invalidated.append(f"{tool} action did not work as assumed")
            continue
        if _is_empty(content):
            any_empty = True
            delta -= 0.08
            invalidated.append(f"{tool} found nothing for the current lead")
            continue
        if any(sig in content.lower() for sig in _FAIL_SIGNALS):
            any_error = True
            delta -= 0.12
            invalidated.append(f"{tool} reported a failing verification")
            continue

        # Useful, non-empty result.
        f = _extract_focus(content)
        for key in focus:
            focus[key] = sorted(set(focus[key]) | set(f[key]))[:8]
        new_items = [v for vals in f.values() for v in vals if v not in prior_all]
        if new_items:
            learned.append(f"{tool}: found {', '.join(new_items[:5])}")
            delta += 0.12
        else:
            # Re-confirmed something already known.
            confirmed = [v for vals in f.values() for v in vals if v in prior_all]
            if confirmed:
                strengthened.append(f"{tool} re-confirmed {', '.join(confirmed[:3])}")
                delta += 0.03
            else:
                learned.append(f"{tool}: returned a result")
                delta += 0.05

        # Redundancy: read a file/symbol we already explored and learned nothing new.
        for fid in (f"file:{p}" for p in f["files"]):
            if fid in explored and not new_items:
                any_redundant = True

    needs_more_evidence = any_error or any_empty or not learned
    plan_still_valid = not (any_error and not learned)

    summary_bits = []
    if learned:
        summary_bits.append(f"{len(learned)} new finding(s)")
    if invalidated:
        summary_bits.append(f"{len(invalidated)} lead(s) invalidated")
    if strengthened:
        summary_bits.append(f"{len(strengthened)} confirmation(s)")
    summary = "; ".join(summary_bits) or "no new information"

    return {
        "learned": learned,
        "invalidated_assumptions": invalidated,
        "strengthened_assumptions": strengthened,
        "needs_more_evidence": needs_more_evidence,
        "plan_still_valid": plan_still_valid,
        "focus": focus,
        "redundant": any_redundant,
        "confidence_delta": round(clamp(delta, -1.0, 1.0), 4),
        "summary": summary,
    }

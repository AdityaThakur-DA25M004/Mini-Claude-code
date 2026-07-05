"""Dynamic, gap-driven retrieval hints (Goal 7).

Rather than building all context up front, the loop identifies *missing
information* from the current observation and suggests retrieving only what is
needed next: imports, tests, implementation, or documentation. The suggestions
are advisory — the model still issues the actual ``retrieve_context``/``read_file``
call — so the existing token-budgeting path (:mod:`agent.context.budgeting`) is
untouched. This keeps context small and just-in-time.
"""

from __future__ import annotations

from typing import Any

# What phrases in a missing-evidence entry imply which retrieval kind.
_KIND_TRIGGERS = {
    "imports": ("import", "dependency", "dependencies", "module"),
    "tests": ("test", "failing", "assertion", "coverage", "verify"),
    "implementation": ("implement", "definition", "body", "logic", "function", "method"),
    "documentation": ("doc", "readme", "usage", "example", "how to"),
}


def derive_hints(analysis: dict[str, Any], evidence: dict[str, Any]) -> list[dict[str, Any]]:
    """Produce gap-driven retrieval hints from analysis + missing evidence."""
    if not analysis.get("needs_more_evidence"):
        return []

    focus = analysis.get("focus", {})
    targets = focus.get("files", []) or focus.get("functions", []) or ["the current lead"]
    target = targets[0]

    missing_text = " ".join(evidence.get("missing", [])).lower()
    kinds: list[str] = [
        kind for kind, triggers in _KIND_TRIGGERS.items()
        if any(trig in missing_text for trig in triggers)
    ]
    if not kinds:
        # Default progression when the gap is unspecified: get the implementation.
        kinds = ["implementation"]

    return [
        {"need": kind, "for": target, "reason": f"missing {kind} context to advance"}
        for kind in kinds[:2]
    ]


def render_hint_text(hints: list[dict[str, Any]]) -> str:
    """Render hints as a compact instruction the model can act on next turn."""
    if not hints:
        return ""
    lines = ["Retrieval guidance (pull only what you still need):"]
    for h in hints:
        lines.append(f"  - retrieve {h['need']} for {h['for']} — {h['reason']}")
    return "\n".join(lines)

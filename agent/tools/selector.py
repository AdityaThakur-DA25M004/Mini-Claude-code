"""ToolSelector: select the best candidate tool for an invocation.

Selection is a pure, side-effect-free operation; no execution happens here.
"""

from __future__ import annotations

import time

from agent.tools.exceptions import SelectionError
from agent.tools.models import Tool, ToolInvocation, ToolPriority, ToolSelection

_PRIORITY_ORDER: dict[ToolPriority, int] = {p: i for i, p in enumerate(ToolPriority)}


class ToolSelector:
    """Selects the best :class:`Tool` from a list of candidates.

    Selection criteria (Phase 5 — single-pass, <5 ms target):
    1. Prefer higher priority (Critical > High > Normal > Low > Background).
    2. Among equal priority, prefer the first candidate (insertion/resolution order).

    Later phases can add: health score, language affinity, recent-failure skip,
    estimated cost, repository-type affinity.
    """

    def select(
        self,
        candidates: list[Tool],
        invocation: ToolInvocation,
    ) -> ToolSelection:
        """Return a :class:`ToolSelection` for the given ``invocation``.

        Raises :class:`SelectionError` when ``candidates`` is empty.
        """
        if not candidates:
            raise SelectionError(
                f"No candidates available to select for tool '{invocation.tool_name}'"
            )

        t0 = time.perf_counter()

        # Pick the highest-priority candidate; stable relative to insertion order.
        selected = min(candidates, key=lambda t: _PRIORITY_ORDER.get(t.priority, 999))

        duration_ms = (time.perf_counter() - t0) * 1000

        return ToolSelection(
            invocation_id=invocation.invocation_id,
            tool_name=selected.name,
            reason="highest_priority_candidate",
            candidates_considered=len(candidates),
            selection_duration_ms=duration_ms,
        )

"""CapabilityResolver: translate a CapabilityRequirement into candidate tools."""

from __future__ import annotations

from agent.tools.capabilities import ToolCapabilityKind
from agent.tools.models import CapabilityRequirement, Tool, ToolPriority
from agent.tools.registry import ToolRegistry

_PRIORITY_ORDER: dict[ToolPriority, int] = {p: i for i, p in enumerate(ToolPriority)}


class CapabilityResolver:
    """Resolves a :class:`CapabilityRequirement` to an ordered list of candidate tools.

    Candidates satisfy **all** required capabilities.  Results are sorted by
    priority (Critical < High < Normal < Low < Background; lower index = higher priority).
    If a preferred tool is specified it is moved to the front when present.

    Target: resolution <5 ms for a registry of ≤ 1 000 tools.
    """

    def resolve(
        self,
        requirement: CapabilityRequirement,
        registry: ToolRegistry,
    ) -> list[Tool]:
        """Return tools that satisfy every capability in ``requirement``.

        Returns an empty list when no candidates exist.
        """
        if not requirement.required_capabilities:
            return []

        # Build intersection across all required capability sets.
        candidate_names: set[str] | None = None
        for kind in requirement.required_capabilities:
            names = {t.name for t in registry.lookup_by_capability(kind)}
            if candidate_names is None:
                candidate_names = names
            else:
                candidate_names &= names

        if not candidate_names:
            return []

        candidates = [t for t in registry.list_all() if t.name in candidate_names]

        # Sort by priority; stable sort preserves registration order within same priority.
        candidates.sort(key=lambda t: _PRIORITY_ORDER.get(t.priority, 999))

        # Move preferred tool to the front if it is in the result set.
        if requirement.preferred_tool:
            for i, t in enumerate(candidates):
                if t.name == requirement.preferred_tool:
                    candidates.insert(0, candidates.pop(i))
                    break

        return candidates

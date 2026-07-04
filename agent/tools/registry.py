"""ToolRegistry: discover, register, and look up tools by name or capability."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from agent.tools.capabilities import BUILT_IN_CAPABILITIES, ToolCapabilityKind
from agent.tools.exceptions import RegistryError, ToolNotFoundError
from agent.tools.models import Tool, ToolPriority
from agent.tools.policies import BUILT_IN_POLICIES, DEFAULT_POLICY, ToolPolicy


@dataclass
class _ToolEntry:
    tool:     Tool
    callable: Callable[..., Any]
    policy:   ToolPolicy


class ToolRegistry:
    """In-memory registry of tools indexed by name and capability.

    Supports dynamic registration and unregistration.  All operations are O(1)
    by name and O(k) by capability (where k = tools that have that capability).
    """

    def __init__(self) -> None:
        self._by_name: dict[str, _ToolEntry] = {}
        self._by_capability: dict[ToolCapabilityKind, list[str]] = defaultdict(list)

    # ── registration ─────────────────────────────────────────────────────────

    def register(
        self,
        tool: Tool,
        callable: Callable[..., Any],
        policy: ToolPolicy | None = None,
    ) -> None:
        """Register ``tool`` with its implementation and optional policy.

        Re-registering an existing name replaces the previous entry.
        """
        if not tool.name:
            raise RegistryError("Tool name must not be empty")

        resolved_policy = (
            policy
            or BUILT_IN_POLICIES.get(tool.name)
            or DEFAULT_POLICY
        )
        entry = _ToolEntry(tool=tool, callable=callable, policy=resolved_policy)

        if tool.name in self._by_name:
            # Clean up old capability index entries before replacing.
            old_tool = self._by_name[tool.name].tool
            for kind in old_tool.capabilities:
                lst = self._by_capability[kind]
                if tool.name in lst:
                    lst.remove(tool.name)

        self._by_name[tool.name] = entry
        for kind in tool.capabilities:
            if tool.name not in self._by_capability[kind]:
                self._by_capability[kind].append(tool.name)

    def unregister(self, name: str) -> None:
        """Remove a tool from the registry.  Raises :class:`ToolNotFoundError` if absent."""
        if name not in self._by_name:
            raise ToolNotFoundError(f"Cannot unregister unknown tool '{name}'")
        entry = self._by_name.pop(name)
        for kind in entry.tool.capabilities:
            lst = self._by_capability[kind]
            if name in lst:
                lst.remove(name)

    # ── lookups ───────────────────────────────────────────────────────────────

    def lookup_by_name(self, name: str) -> Tool | None:
        """Return the :class:`Tool` descriptor for ``name``, or None if not registered."""
        entry = self._by_name.get(name)
        return entry.tool if entry else None

    def lookup_by_capability(self, kind: ToolCapabilityKind) -> list[Tool]:
        """Return all tools that advertise ``kind`` as a capability."""
        names = self._by_capability.get(kind, [])
        return [self._by_name[n].tool for n in names if n in self._by_name]

    def get_callable(self, name: str) -> Callable[..., Any] | None:
        """Return the implementation callable for ``name``, or None."""
        entry = self._by_name.get(name)
        return entry.callable if entry else None

    def get_policy(self, name: str) -> ToolPolicy | None:
        """Return the :class:`ToolPolicy` for ``name``, or None."""
        entry = self._by_name.get(name)
        return entry.policy if entry else None

    def list_all(self) -> list[Tool]:
        """Return all registered :class:`Tool` descriptors in registration order."""
        return [e.tool for e in self._by_name.values()]

    def __len__(self) -> int:
        return len(self._by_name)

    def __contains__(self, name: object) -> bool:
        return name in self._by_name

    # ── auto-registration from agent_tools.TOOLS ──────────────────────────────

    def auto_register_from_list(self, tool_fns: list[Any]) -> None:
        """Register every tool in ``tool_fns`` (from ``agent.agent_tools.TOOLS``).

        Tool names are extracted via the ``.name`` attribute (set by LangChain's
        ``@tool`` decorator) or ``__name__``.  Capabilities come from
        :data:`~agent.tools.capabilities.BUILT_IN_CAPABILITIES`; unknown tools get
        an empty capability tuple.

        Failures are silently skipped so a broken import never crashes the agent.
        """
        for tool_fn in tool_fns:
            try:
                name = (
                    getattr(tool_fn, "name", None)
                    or getattr(tool_fn, "__name__", None)
                )
                if not name:
                    continue  # skip entries with no resolvable name
                capabilities = BUILT_IN_CAPABILITIES.get(name, ())
                description  = getattr(tool_fn, "description", "") or ""
                tool = Tool(
                    name=name,
                    description=description,
                    capabilities=capabilities,
                    priority=ToolPriority.Normal,
                )
                self.register(tool, tool_fn)
            except Exception:
                pass  # never let registration failure crash the agent

"""Tests for ToolSelector and CapabilityResolver."""

from __future__ import annotations

import pytest

from agent.tools.capabilities import ToolCapabilityKind
from agent.tools.exceptions import SelectionError
from agent.tools.models import (
    CapabilityRequirement,
    Tool,
    ToolInvocation,
    ToolPriority,
    ToolSelection,
)
from agent.tools.registry import ToolRegistry
from agent.tools.resolver import CapabilityResolver
from agent.tools.selector import ToolSelector


def _tool(name: str, caps: tuple = (), priority: ToolPriority = ToolPriority.Normal) -> Tool:
    return Tool(name=name, capabilities=caps, priority=priority)


def _inv(tool_name: str = "t") -> ToolInvocation:
    return ToolInvocation(tool_name=tool_name, args={})


def _fn():
    return "ok"


# ── ToolSelector ──────────────────────────────────────────────────────────────


class TestToolSelector:
    def test_returns_selection(self) -> None:
        sel = ToolSelector().select([_tool("a")], _inv("a"))
        assert isinstance(sel, ToolSelection)

    def test_selected_tool_name(self) -> None:
        sel = ToolSelector().select([_tool("a")], _inv("a"))
        assert sel.tool_name == "a"

    def test_empty_candidates_raises(self) -> None:
        with pytest.raises(SelectionError):
            ToolSelector().select([], _inv("a"))

    def test_candidates_considered_count(self) -> None:
        tools = [_tool("a"), _tool("b"), _tool("c")]
        sel = ToolSelector().select(tools, _inv("a"))
        assert sel.candidates_considered == 3

    def test_prefers_critical_over_normal(self) -> None:
        tools = [
            _tool("normal", priority=ToolPriority.Normal),
            _tool("critical", priority=ToolPriority.Critical),
        ]
        sel = ToolSelector().select(tools, _inv("normal"))
        assert sel.tool_name == "critical"

    def test_prefers_high_over_low(self) -> None:
        tools = [
            _tool("low", priority=ToolPriority.Low),
            _tool("high", priority=ToolPriority.High),
        ]
        sel = ToolSelector().select(tools, _inv("low"))
        assert sel.tool_name == "high"

    def test_single_candidate_selected(self) -> None:
        sel = ToolSelector().select([_tool("only")], _inv("only"))
        assert sel.tool_name == "only"

    def test_selection_duration_is_fast(self) -> None:
        tools = [_tool(f"tool_{i}") for i in range(20)]
        sel = ToolSelector().select(tools, _inv("tool_0"))
        # Generous bound: only catches a catastrophic regression. A tight
        # wall-clock threshold flakes on slow/loaded shared CI runners.
        assert sel.selection_duration_ms < 500.0

    def test_invocation_id_carried(self) -> None:
        inv = _inv("t")
        sel = ToolSelector().select([_tool("t")], inv)
        assert sel.invocation_id == inv.invocation_id

    def test_reason_populated(self) -> None:
        sel = ToolSelector().select([_tool("t")], _inv("t"))
        assert sel.reason != ""


# ── CapabilityResolver ────────────────────────────────────────────────────────


class TestCapabilityResolver:
    def _registry(self) -> ToolRegistry:
        reg = ToolRegistry()
        reg.register(_tool("read_file", (ToolCapabilityKind.FileRead,)), _fn)
        reg.register(_tool("list_files", (ToolCapabilityKind.FileRead,)), _fn)
        reg.register(
            _tool("write_and_test", (ToolCapabilityKind.FileWrite, ToolCapabilityKind.CodeEditing)),
            _fn,
        )
        reg.register(_tool("run_tests", (ToolCapabilityKind.Testing,)), _fn)
        return reg

    def test_single_capability(self) -> None:
        reg = self._registry()
        req = CapabilityRequirement(required_capabilities=(ToolCapabilityKind.FileRead,))
        candidates = CapabilityResolver().resolve(req, reg)
        names = {t.name for t in candidates}
        assert "read_file" in names
        assert "list_files" in names

    def test_intersection_of_two_capabilities(self) -> None:
        reg = self._registry()
        req = CapabilityRequirement(
            required_capabilities=(ToolCapabilityKind.FileWrite, ToolCapabilityKind.CodeEditing)
        )
        candidates = CapabilityResolver().resolve(req, reg)
        assert len(candidates) == 1
        assert candidates[0].name == "write_and_test"

    def test_empty_when_no_match(self) -> None:
        reg = self._registry()
        req = CapabilityRequirement(required_capabilities=(ToolCapabilityKind.Review,))
        assert CapabilityResolver().resolve(req, reg) == []

    def test_empty_requirement_returns_empty(self) -> None:
        reg = self._registry()
        req = CapabilityRequirement(required_capabilities=())
        assert CapabilityResolver().resolve(req, reg) == []

    def test_preferred_tool_moved_to_front(self) -> None:
        reg = self._registry()
        req = CapabilityRequirement(
            required_capabilities=(ToolCapabilityKind.FileRead,),
            preferred_tool="list_files",
        )
        candidates = CapabilityResolver().resolve(req, reg)
        assert candidates[0].name == "list_files"

    def test_priority_ordering(self) -> None:
        reg = ToolRegistry()
        reg.register(_tool("low", (ToolCapabilityKind.Retrieval,), ToolPriority.Low), _fn)
        reg.register(_tool("high", (ToolCapabilityKind.Retrieval,), ToolPriority.High), _fn)
        req = CapabilityRequirement(required_capabilities=(ToolCapabilityKind.Retrieval,))
        candidates = CapabilityResolver().resolve(req, reg)
        assert candidates[0].name == "high"

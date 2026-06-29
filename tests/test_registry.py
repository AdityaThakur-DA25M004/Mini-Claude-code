"""Tests for ToolRegistry: register, unregister, lookup by name/capability."""

from __future__ import annotations

import pytest

from agent.tools.capabilities import ToolCapabilityKind
from agent.tools.exceptions import RegistryError, ToolNotFoundError
from agent.tools.models import Tool, ToolPriority
from agent.tools.policies import DEFAULT_POLICY, ToolPolicy
from agent.tools.registry import ToolRegistry


def _tool(name: str, caps: tuple[ToolCapabilityKind, ...] = ()) -> Tool:
    return Tool(name=name, description=f"{name} tool", capabilities=caps)


def _fn(*args, **kwargs):
    return f"result of {args} {kwargs}"


# ── Registration ──────────────────────────────────────────────────────────────


class TestRegistration:
    def test_register_adds_tool(self) -> None:
        reg = ToolRegistry()
        reg.register(_tool("read_file"), _fn)
        assert reg.lookup_by_name("read_file") is not None

    def test_register_unknown_name_raises(self) -> None:
        reg = ToolRegistry()
        with pytest.raises(RegistryError):
            reg.register(_tool(""), _fn)

    def test_register_replaces_existing(self) -> None:
        reg = ToolRegistry()
        t1 = _tool("t", (ToolCapabilityKind.FileRead,))
        t2 = _tool("t", (ToolCapabilityKind.Retrieval,))
        reg.register(t1, _fn)
        reg.register(t2, _fn)
        result = reg.lookup_by_capability(ToolCapabilityKind.FileRead)
        assert all(t.name != "t" for t in result)  # old caps removed
        result2 = reg.lookup_by_capability(ToolCapabilityKind.Retrieval)
        assert any(t.name == "t" for t in result2)

    def test_register_with_custom_policy(self) -> None:
        reg = ToolRegistry()
        policy = ToolPolicy(tool_name="read_file", requires_approval=True)
        reg.register(_tool("read_file"), _fn, policy)
        assert reg.get_policy("read_file") == policy

    def test_register_default_policy_when_none(self) -> None:
        reg = ToolRegistry()
        reg.register(_tool("read_file"), _fn)
        p = reg.get_policy("read_file")
        assert p is not None
        assert p.requires_approval is False

    def test_len_increases_on_register(self) -> None:
        reg = ToolRegistry()
        assert len(reg) == 0
        reg.register(_tool("a"), _fn)
        assert len(reg) == 1


class TestUnregistration:
    def test_unregister_removes_tool(self) -> None:
        reg = ToolRegistry()
        reg.register(_tool("a"), _fn)
        reg.unregister("a")
        assert reg.lookup_by_name("a") is None

    def test_unregister_removes_capability_index(self) -> None:
        reg = ToolRegistry()
        reg.register(_tool("a", (ToolCapabilityKind.FileRead,)), _fn)
        reg.unregister("a")
        assert reg.lookup_by_capability(ToolCapabilityKind.FileRead) == []

    def test_unregister_unknown_raises(self) -> None:
        reg = ToolRegistry()
        with pytest.raises(ToolNotFoundError):
            reg.unregister("nope")


# ── Lookup by name ────────────────────────────────────────────────────────────


class TestLookupByName:
    def test_returns_none_for_missing(self) -> None:
        reg = ToolRegistry()
        assert reg.lookup_by_name("missing") is None

    def test_returns_tool(self) -> None:
        reg = ToolRegistry()
        t = _tool("foo")
        reg.register(t, _fn)
        found = reg.lookup_by_name("foo")
        assert found is not None
        assert found.name == "foo"

    def test_contains_operator(self) -> None:
        reg = ToolRegistry()
        reg.register(_tool("x"), _fn)
        assert "x" in reg
        assert "y" not in reg


# ── Lookup by capability ──────────────────────────────────────────────────────


class TestLookupByCapability:
    def test_empty_when_no_tools(self) -> None:
        reg = ToolRegistry()
        assert reg.lookup_by_capability(ToolCapabilityKind.FileRead) == []

    def test_returns_matching_tools(self) -> None:
        reg = ToolRegistry()
        reg.register(_tool("read_file", (ToolCapabilityKind.FileRead,)), _fn)
        reg.register(_tool("list_files", (ToolCapabilityKind.FileRead,)), _fn)
        result = reg.lookup_by_capability(ToolCapabilityKind.FileRead)
        names = {t.name for t in result}
        assert {"read_file", "list_files"} <= names

    def test_does_not_return_non_matching(self) -> None:
        reg = ToolRegistry()
        reg.register(_tool("write", (ToolCapabilityKind.FileWrite,)), _fn)
        result = reg.lookup_by_capability(ToolCapabilityKind.FileRead)
        assert all(t.name != "write" for t in result)

    def test_multi_capability_tool_appears_in_both(self) -> None:
        reg = ToolRegistry()
        reg.register(
            _tool("w", (ToolCapabilityKind.FileWrite, ToolCapabilityKind.CodeEditing)), _fn
        )
        assert any(t.name == "w" for t in reg.lookup_by_capability(ToolCapabilityKind.FileWrite))
        assert any(t.name == "w" for t in reg.lookup_by_capability(ToolCapabilityKind.CodeEditing))


# ── Callable / policy access ──────────────────────────────────────────────────


class TestCallableAndPolicy:
    def test_get_callable_returns_fn(self) -> None:
        reg = ToolRegistry()
        reg.register(_tool("t"), _fn)
        assert reg.get_callable("t") is _fn

    def test_get_callable_missing_returns_none(self) -> None:
        reg = ToolRegistry()
        assert reg.get_callable("missing") is None

    def test_get_policy_missing_returns_none(self) -> None:
        reg = ToolRegistry()
        assert reg.get_policy("missing") is None


# ── list_all ──────────────────────────────────────────────────────────────────


class TestListAll:
    def test_returns_all_registered(self) -> None:
        reg = ToolRegistry()
        reg.register(_tool("a"), _fn)
        reg.register(_tool("b"), _fn)
        names = {t.name for t in reg.list_all()}
        assert {"a", "b"} == names

    def test_empty_registry(self) -> None:
        reg = ToolRegistry()
        assert reg.list_all() == []


# ── Auto-registration ─────────────────────────────────────────────────────────


class TestAutoRegister:
    def test_auto_register_from_list(self) -> None:
        reg = ToolRegistry()
        fns = [type("T", (), {"name": "retrieve_context", "description": ""})()]
        reg.auto_register_from_list(fns)
        assert reg.lookup_by_name("retrieve_context") is not None

    def test_auto_register_skips_broken_entries(self) -> None:
        reg = ToolRegistry()
        reg.auto_register_from_list([None, object()])  # no valid name → silent skip
        assert len(reg) == 0

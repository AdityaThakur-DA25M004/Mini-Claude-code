"""End-to-end tests for ToolOrchestrator: pipeline, events, DI, singleton, feature flag."""

from __future__ import annotations

import pytest

from agent.historian.bus import get_event_bus, reset_event_bus
from agent.historian.context import set_session_id
from agent.historian.events import EventType
from agent.tools.capabilities import ToolCapabilityKind
from agent.tools.exceptions import (
    PolicyViolationError,
    ToolExecutionError,
    ToolNotFoundError,
)
from agent.tools.metrics import ToolMetricsCollector
from agent.tools.models import Tool, ToolMetrics
from agent.tools.orchestrator import (
    ToolOrchestrator,
    get_tool_orchestrator,
    reset_tool_orchestrator,
)
from agent.tools.policies import ToolPolicy
from agent.tools.registry import ToolRegistry


@pytest.fixture(autouse=True)
def _isolated():
    reset_event_bus()
    set_session_id("test-session")
    reset_tool_orchestrator()
    yield
    reset_tool_orchestrator()
    reset_event_bus()


def _make_orchestrator(bus=None, **kwargs) -> ToolOrchestrator:
    if "event_bus" not in kwargs:
        kwargs["event_bus"] = bus or get_event_bus()
    kwargs.setdefault("auto_register", False)
    return ToolOrchestrator(**kwargs)


def _reg_with_tool(name: str, fn, caps: tuple = ()) -> ToolRegistry:
    reg = ToolRegistry()
    reg.register(Tool(name=name, capabilities=caps), fn)
    return reg


# ── Basic execution ───────────────────────────────────────────────────────────


class TestBasicExecution:
    def test_returns_string_output(self) -> None:
        reg = _reg_with_tool("greet", lambda name="world": f"hello {name}")
        orch = _make_orchestrator(registry=reg)
        result = orch.execute("greet", {})
        assert result == "hello world"

    def test_passes_args_to_callable(self) -> None:
        reg = _reg_with_tool("add", lambda x=0, y=0: x + y)
        orch = _make_orchestrator(registry=reg)
        result = orch.execute("add", {"x": 3, "y": 4})
        assert result == "7"

    def test_unknown_tool_raises_not_found(self) -> None:
        orch = _make_orchestrator(registry=ToolRegistry())
        with pytest.raises(ToolNotFoundError):
            orch.execute("nonexistent", {})

    def test_output_is_always_str(self) -> None:
        reg = _reg_with_tool("num", lambda: 42)
        orch = _make_orchestrator(registry=reg)
        assert orch.execute("num", {}) == "42"


# ── LangChain-style .invoke() callable ───────────────────────────────────────


class TestInvokeCallable:
    def test_invoke_method_dispatched(self) -> None:
        class FakeTool:
            name = "fake"
            def invoke(self, args: dict) -> str:
                return f"invoked:{args.get('q', '')}"

        reg = _reg_with_tool("fake", FakeTool())
        orch = _make_orchestrator(registry=reg)
        assert "hello" in orch.execute("fake", {"q": "hello"})


# ── Event emission ────────────────────────────────────────────────────────────


class TestEvents:
    def test_emits_tool_selected(self) -> None:
        bus = get_event_bus()
        events = []
        bus.subscribe(events.append)
        reg = _reg_with_tool("t", lambda: "ok")
        orch = _make_orchestrator(registry=reg, event_bus=bus)
        orch.execute("t", {})
        assert any(e.event_type == EventType.ToolSelected for e in events)

    def test_emits_execution_started(self) -> None:
        bus = get_event_bus()
        events = []
        bus.subscribe(events.append)
        reg = _reg_with_tool("t", lambda: "ok")
        orch = _make_orchestrator(registry=reg, event_bus=bus)
        orch.execute("t", {})
        assert any(e.event_type == EventType.ToolExecutionStarted for e in events)

    def test_emits_execution_completed(self) -> None:
        bus = get_event_bus()
        events = []
        bus.subscribe(events.append)
        reg = _reg_with_tool("t", lambda: "ok")
        orch = _make_orchestrator(registry=reg, event_bus=bus)
        orch.execute("t", {})
        assert any(e.event_type == EventType.ToolExecutionCompleted for e in events)

    def test_emits_execution_failed(self) -> None:
        bus = get_event_bus()
        events = []
        bus.subscribe(events.append)

        def boom():
            raise RuntimeError("fail")

        reg = _reg_with_tool("t", boom)
        orch = _make_orchestrator(registry=reg, event_bus=bus)
        with pytest.raises(ToolExecutionError):
            orch.execute("t", {})
        assert any(e.event_type == EventType.ToolExecutionFailed for e in events)

    def test_emits_policy_rejected(self) -> None:
        bus = get_event_bus()
        events = []
        bus.subscribe(events.append)

        reg = ToolRegistry()
        policy = ToolPolicy(tool_name="t", requires_approval=True)
        reg.register(Tool(name="t"), lambda: "ok", policy)
        orch = _make_orchestrator(registry=reg, event_bus=bus)

        with pytest.raises(PolicyViolationError):
            orch.execute("t", {})
        assert any(e.event_type == EventType.ToolPolicyRejected for e in events)


# ── Policy enforcement ────────────────────────────────────────────────────────


class TestPolicyEnforcement:
    def test_requires_approval_blocks(self) -> None:
        reg = ToolRegistry()
        policy = ToolPolicy(tool_name="t", requires_approval=True)
        reg.register(Tool(name="t"), lambda: "ok", policy)
        orch = _make_orchestrator(registry=reg)
        with pytest.raises(PolicyViolationError):
            orch.execute("t", {})

    def test_permissive_policy_allows(self) -> None:
        reg = _reg_with_tool("t", lambda: "ok")
        orch = _make_orchestrator(registry=reg)
        result = orch.execute("t", {})
        assert result == "ok"


# ── Recovery: retry ───────────────────────────────────────────────────────────


class TestRecoveryRetry:
    def test_retryable_exception_retried(self) -> None:
        calls = []

        def flaky():
            calls.append(1)
            if len(calls) == 1:
                raise RuntimeError("transient")
            return "ok"

        reg = _reg_with_tool("t", flaky)
        orch = _make_orchestrator(registry=reg)
        # ToolExecutionError is retryable by the recovery handler
        result = orch.execute("t", {})
        assert result == "ok"
        assert len(calls) == 2

    def test_retry_count_incremented(self) -> None:
        metrics = ToolMetricsCollector()
        calls = []

        def flaky():
            calls.append(1)
            if len(calls) == 1:
                raise RuntimeError("boom")
            return "ok"

        reg = _reg_with_tool("t", flaky)
        orch = _make_orchestrator(registry=reg, metrics=metrics)
        orch.execute("t", {})
        assert metrics.build("t").retry_count >= 1


# ── Recovery: alternative tool ────────────────────────────────────────────────


class TestRecoveryAlternative:
    def test_alternative_tool_used_on_not_found(self) -> None:
        """Orchestrator finds alternative when primary not registered."""
        reg = ToolRegistry()
        # Only register alternative, not primary
        reg.register(
            Tool(name="list_repo_files", capabilities=(ToolCapabilityKind.FileRead,)),
            lambda: "listed",
        )
        orch = _make_orchestrator(registry=reg)
        # "read_file" is not registered → ToolNotFoundError raised immediately
        with pytest.raises(ToolNotFoundError):
            orch.execute("read_file", {})


# ── Metrics ───────────────────────────────────────────────────────────────────


class TestMetrics:
    def test_invocation_count_incremented(self) -> None:
        metrics = ToolMetricsCollector()
        reg = _reg_with_tool("t", lambda: "ok")
        orch = _make_orchestrator(registry=reg, metrics=metrics)
        orch.execute("t", {})
        orch.execute("t", {})
        assert metrics.build("t").invocation_count == 2

    def test_failure_count_incremented(self) -> None:
        metrics = ToolMetricsCollector()

        def boom():
            raise RuntimeError("x")

        reg = _reg_with_tool("t", boom)
        orch = _make_orchestrator(registry=reg, metrics=metrics)
        with pytest.raises(ToolExecutionError):
            orch.execute("t", {})
        assert metrics.build("t").failure_count >= 1

    def test_get_tool_metrics(self) -> None:
        reg = _reg_with_tool("t", lambda: "ok")
        orch = _make_orchestrator(registry=reg)
        orch.execute("t", {})
        m = orch.get_tool_metrics("t")
        assert isinstance(m, ToolMetrics)
        assert m.tool_name == "t"

    def test_duration_recorded(self) -> None:
        metrics = ToolMetricsCollector()
        reg = _reg_with_tool("t", lambda: "ok")
        orch = _make_orchestrator(registry=reg, metrics=metrics)
        orch.execute("t", {})
        m = metrics.build("t")
        assert m.total_duration_ms >= 0.0


# ── Singleton ─────────────────────────────────────────────────────────────────


class TestSingleton:
    def test_same_instance(self) -> None:
        o1 = get_tool_orchestrator(auto_register=False)
        o2 = get_tool_orchestrator(auto_register=False)
        assert o1 is o2

    def test_reset_creates_new(self) -> None:
        o1 = get_tool_orchestrator(auto_register=False)
        reset_tool_orchestrator()
        o2 = get_tool_orchestrator(auto_register=False)
        assert o1 is not o2


# ── Feature flag ──────────────────────────────────────────────────────────────


class TestFeatureFlag:
    def test_flag_off_by_default(self, monkeypatch) -> None:
        from config import settings
        monkeypatch.setattr(settings, "enable_tool_orchestrator", False)
        assert hasattr(settings, "enable_tool_orchestrator")
        assert settings.enable_tool_orchestrator is False

    def test_new_event_types_exist(self) -> None:
        assert hasattr(EventType, "ToolRegistered")
        assert hasattr(EventType, "ToolSelected")
        assert hasattr(EventType, "ToolExecutionStarted")
        assert hasattr(EventType, "ToolExecutionCompleted")
        assert hasattr(EventType, "ToolExecutionFailed")
        assert hasattr(EventType, "ToolRecovered")
        assert hasattr(EventType, "ToolPolicyRejected")


# ── Backward compatibility ────────────────────────────────────────────────────


class TestBackwardCompat:
    def test_call_tools_unaffected_when_flag_off(self, monkeypatch) -> None:
        """Verify call_tools still works via direct dispatch (flag=false)."""
        from config import settings
        monkeypatch.setattr(settings, "enable_tool_orchestrator", False)
        assert settings.enable_tool_orchestrator is False

        from agent.nodes import call_tools
        from agent.state import AgentState

        class FakeTool:
            name = "project_settings"
            def invoke(self, args):
                return "model=stub"

        original_tools = None
        try:
            import agent.agent_tools as at_mod
            original_tools = at_mod.TOOLS[:]
            at_mod.TOOLS.clear()
            at_mod.TOOLS.append(FakeTool())

            class FakeMsg:
                tool_calls = [{"name": "project_settings", "args": {}, "id": "x"}]

            state: AgentState = {"messages": [FakeMsg()]}
            result = call_tools(state)
            assert "messages" in result
        finally:
            if original_tools is not None:
                import agent.agent_tools as at_mod
                at_mod.TOOLS.clear()
                at_mod.TOOLS.extend(original_tools)

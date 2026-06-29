"""Tests for ToolExecutor: happy path, timeout, exception handling, metrics."""

from __future__ import annotations

import time

import pytest

from agent.tools.exceptions import ToolExecutionError, ToolTimeoutError
from agent.tools.executor import ToolExecutor
from agent.tools.models import ToolExecutionResult, ToolInvocation
from agent.tools.policies import DEFAULT_POLICY, ToolPolicy


def _inv(name: str = "tool", args: dict | None = None) -> ToolInvocation:
    return ToolInvocation(tool_name=name, args=args or {})


def _policy(timeout: float = 0.0, **kwargs) -> ToolPolicy:
    return ToolPolicy(tool_name="*", max_execution_time_s=timeout, **kwargs)


class TestHappyPath:
    def test_returns_result_object(self) -> None:
        result = ToolExecutor().execute(_inv(), lambda: "ok", DEFAULT_POLICY)
        assert isinstance(result, ToolExecutionResult)

    def test_success_is_true(self) -> None:
        result = ToolExecutor().execute(_inv(), lambda: "ok", DEFAULT_POLICY)
        assert result.success is True

    def test_output_is_string(self) -> None:
        result = ToolExecutor().execute(_inv(), lambda: 42, DEFAULT_POLICY)
        assert result.output == "42"

    def test_output_from_kwargs_callable(self) -> None:
        def fn(x: int = 0) -> str:
            return f"x={x}"
        result = ToolExecutor().execute(_inv(args={"x": 7}), fn, DEFAULT_POLICY)
        assert result.output == "x=7"

    def test_policy_checked_is_true(self) -> None:
        result = ToolExecutor().execute(_inv(), lambda: "ok", DEFAULT_POLICY)
        assert result.policy_checked is True

    def test_duration_ms_positive(self) -> None:
        result = ToolExecutor().execute(_inv(), lambda: "ok", DEFAULT_POLICY)
        assert result.duration_ms >= 0.0

    def test_invocation_id_carried(self) -> None:
        inv = _inv()
        result = ToolExecutor().execute(inv, lambda: "ok", DEFAULT_POLICY)
        assert result.invocation_id == inv.invocation_id

    def test_tool_name_carried(self) -> None:
        inv = _inv("my_tool")
        result = ToolExecutor().execute(inv, lambda: "ok", DEFAULT_POLICY)
        assert result.tool_name == "my_tool"


class TestLangChainStyleCallable:
    """Tools from agent_tools have an .invoke(dict) method."""

    def test_invoke_method_used(self) -> None:
        class FakeTool:
            name = "fake"
            def invoke(self, args: dict) -> str:
                return f"invoked with {args}"

        result = ToolExecutor().execute(_inv(args={"q": "hello"}), FakeTool(), DEFAULT_POLICY)
        assert "hello" in result.output


class TestExceptionHandling:
    def test_exception_raises_tool_execution_error(self) -> None:
        def boom():
            raise ValueError("something went wrong")

        with pytest.raises(ToolExecutionError):
            ToolExecutor().execute(_inv(), boom, DEFAULT_POLICY)

    def test_error_message_contains_original(self) -> None:
        def boom():
            raise RuntimeError("kaboom")

        with pytest.raises(ToolExecutionError, match="kaboom"):
            ToolExecutor().execute(_inv(), boom, DEFAULT_POLICY)


class TestTimeout:
    def test_timeout_raises_tool_timeout_error(self) -> None:
        def slow():
            time.sleep(10)
            return "never"

        policy = _policy(timeout=0.1)  # 100ms timeout
        with pytest.raises(ToolTimeoutError):
            ToolExecutor().execute(_inv(), slow, policy)

    def test_fast_callable_completes_within_timeout(self) -> None:
        policy = _policy(timeout=5.0)  # 5s is generous
        result = ToolExecutor().execute(_inv(), lambda: "fast", policy)
        assert result.success is True

    def test_zero_timeout_means_unlimited(self) -> None:
        policy = _policy(timeout=0.0)
        result = ToolExecutor().execute(_inv(), lambda: "ok", policy)
        assert result.success is True

"""Tests for RecoveryHandler: strategy selection per failure type."""

from __future__ import annotations

import pytest

from agent.tools.capabilities import ToolCapabilityKind
from agent.tools.models import RecoveryAction, RecoveryStrategy, Tool, ToolFailure
from agent.tools.recovery import RecoveryHandler
from agent.tools.registry import ToolRegistry


def _failure(
    tool_name: str = "tool",
    error_type: str = "exception",
    retryable: bool = False,
    error: str = "boom",
) -> ToolFailure:
    return ToolFailure(
        invocation_id="inv_1",
        tool_name=tool_name,
        error=error,
        error_type=error_type,
        retryable=retryable,
    )


def _fn():
    return "ok"


class TestPolicyViolation:
    def test_escalates(self) -> None:
        strategy = RecoveryHandler().handle(_failure(error_type="policy_violation"))
        assert strategy.action == RecoveryAction.Escalate

    def test_max_attempts_zero(self) -> None:
        strategy = RecoveryHandler().handle(_failure(error_type="policy_violation"))
        assert strategy.max_attempts == 0


class TestTimeout:
    def test_retryable_timeout_gets_retry(self) -> None:
        strategy = RecoveryHandler().handle(_failure(error_type="timeout", retryable=True))
        assert strategy.action == RecoveryAction.Retry

    def test_non_retryable_timeout_escalates(self) -> None:
        strategy = RecoveryHandler().handle(_failure(error_type="timeout", retryable=False))
        assert strategy.action == RecoveryAction.Escalate

    def test_retry_max_attempts_one(self) -> None:
        strategy = RecoveryHandler().handle(_failure(error_type="timeout", retryable=True))
        assert strategy.max_attempts == 1


class TestException:
    def test_retryable_exception_gets_retry(self) -> None:
        strategy = RecoveryHandler().handle(_failure(error_type="exception", retryable=True))
        assert strategy.action == RecoveryAction.Retry

    def test_non_retryable_exception_escalates(self) -> None:
        strategy = RecoveryHandler().handle(_failure(error_type="exception", retryable=False))
        assert strategy.action == RecoveryAction.Escalate


class TestNotFound:
    def test_no_registry_escalates(self) -> None:
        strategy = RecoveryHandler().handle(_failure(error_type="not_found"), registry=None)
        assert strategy.action == RecoveryAction.Escalate

    def test_alternative_found_in_registry(self) -> None:
        reg = ToolRegistry()
        reg.register(
            Tool(name="read_file", capabilities=(ToolCapabilityKind.FileRead,)), _fn
        )
        reg.register(
            Tool(name="list_repo_files", capabilities=(ToolCapabilityKind.FileRead,)), _fn
        )
        # "read_file" fails → resolver should find "list_repo_files"
        strategy = RecoveryHandler().handle(
            _failure(tool_name="read_file", error_type="not_found"), registry=reg
        )
        assert strategy.action == RecoveryAction.Alternative
        assert strategy.alternative_tool == "list_repo_files"

    def test_no_alternative_escalates(self) -> None:
        reg = ToolRegistry()
        reg.register(
            Tool(name="read_file", capabilities=(ToolCapabilityKind.FileRead,)), _fn
        )
        # Only one FileRead tool — no alternative possible
        strategy = RecoveryHandler().handle(
            _failure(tool_name="read_file", error_type="not_found"), registry=reg
        )
        assert strategy.action == RecoveryAction.Escalate


class TestUnknownErrorType:
    def test_unknown_type_escalates(self) -> None:
        strategy = RecoveryHandler().handle(_failure(error_type="mystery"))
        assert strategy.action == RecoveryAction.Escalate


class TestRecoveryStrategyModel:
    def test_returns_recovery_strategy(self) -> None:
        strategy = RecoveryHandler().handle(_failure())
        assert isinstance(strategy, RecoveryStrategy)

    def test_failure_id_carried(self) -> None:
        f = _failure()
        strategy = RecoveryHandler().handle(f)
        assert strategy.failure_id == f.failure_id

    def test_reason_populated(self) -> None:
        strategy = RecoveryHandler().handle(_failure())
        assert strategy.reason != ""

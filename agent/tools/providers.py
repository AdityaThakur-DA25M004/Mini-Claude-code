"""Protocol-based dependency injection interfaces for the Tool Orchestrator.

All five protocols are ``@runtime_checkable`` so tests and the orchestrator can
verify an injected dependency at runtime without importing the concrete class.
"""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from agent.tools.models import (
    CapabilityRequirement,
    RecoveryStrategy,
    Tool,
    ToolExecutionResult,
    ToolFailure,
    ToolInvocation,
    ToolSelection,
)
from agent.tools.policies import ToolPolicy


@runtime_checkable
class ToolRegistryProvider(Protocol):
    """Provides access to the tool registry."""

    def lookup_by_name(self, name: str) -> Tool | None: ...
    def get_callable(self, name: str) -> Any: ...
    def get_policy(self, name: str) -> ToolPolicy | None: ...
    def list_all(self) -> list[Tool]: ...


@runtime_checkable
class ToolSelectorProvider(Protocol):
    """Selects the best tool from a list of candidates."""

    def select(
        self,
        candidates: list[Tool],
        invocation: ToolInvocation,
    ) -> ToolSelection: ...


@runtime_checkable
class ToolExecutorProvider(Protocol):
    """Executes a tool invocation."""

    def execute(
        self,
        invocation: ToolInvocation,
        callable: Any,
        policy: ToolPolicy,
    ) -> ToolExecutionResult: ...


@runtime_checkable
class RecoveryProvider(Protocol):
    """Generates a recovery strategy after a tool failure."""

    def handle(
        self,
        failure: ToolFailure,
        registry: Any = None,
    ) -> RecoveryStrategy: ...


@runtime_checkable
class PolicyProvider(Protocol):
    """Enforces tool execution policies."""

    def enforce(
        self,
        tool_name: str,
        invocation: ToolInvocation,
        policy: ToolPolicy,
    ) -> None: ...

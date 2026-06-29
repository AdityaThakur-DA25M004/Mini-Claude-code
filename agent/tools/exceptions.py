"""Exception hierarchy for the Tool Orchestrator (Architecture V2.1, Phase 5)."""

from __future__ import annotations


class ToolOrchestratorError(Exception):
    """Base class for all Tool Orchestrator exceptions."""


class RegistryError(ToolOrchestratorError):
    """Raised for tool registry operations."""


class ToolNotFoundError(RegistryError):
    """Raised when a requested tool is not in the registry."""


class ResolutionError(ToolOrchestratorError):
    """Raised when capability resolution fails to find candidates."""


class SelectionError(ToolOrchestratorError):
    """Raised when no tool can be selected from candidates."""


class SchedulerError(ToolOrchestratorError):
    """Raised for scheduling failures."""


class ExecutorError(ToolOrchestratorError):
    """Base class for execution failures."""


class ToolTimeoutError(ExecutorError):
    """Raised when a tool execution exceeds its time limit."""


class ToolExecutionError(ExecutorError):
    """Raised when a tool raises an unexpected exception during execution."""


class RecoveryError(ToolOrchestratorError):
    """Raised when a recovery strategy itself fails."""


class PolicyViolationError(ToolOrchestratorError):
    """Raised when a tool invocation violates its policy."""

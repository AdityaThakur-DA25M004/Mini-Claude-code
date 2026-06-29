"""Tool Orchestrator package (Architecture V2.1, Phase 5).

Public API — import from here rather than from sub-modules.

Backward-compatibility note
---------------------------
The original ``agent/tools.py`` module contained a ``TOOLS`` list.
That file is now shadowed by this package (Python packages take precedence
over same-name modules).  The ``TOOLS`` symbol is re-exported here so that
existing imports ``from agent.tools import TOOLS`` continue to work unchanged.
"""

# Re-export the legacy TOOLS list so ``from agent.tools import TOOLS`` still works.
try:
    from agent.agent_tools import TOOLS  # noqa: F401  (backward compat re-export)
except Exception:
    TOOLS = []  # type: ignore[assignment]  # fallback if agent_tools unavailable

from agent.tools.capabilities import BUILT_IN_CAPABILITIES, ToolCapabilityKind
from agent.tools.exceptions import (
    ExecutorError,
    PolicyViolationError,
    RecoveryError,
    RegistryError,
    ResolutionError,
    SchedulerError,
    SelectionError,
    ToolExecutionError,
    ToolNotFoundError,
    ToolOrchestratorError,
    ToolTimeoutError,
)
from agent.tools.executor import ToolExecutor
from agent.tools.metrics import ToolMetricsCollector
from agent.tools.models import (
    CapabilityRequirement,
    ExecutionMode,
    RecoveryAction,
    RecoveryStrategy,
    Tool,
    ToolCapability,
    ToolExecution,
    ToolExecutionResult,
    ToolFailure,
    ToolInvocation,
    ToolMetrics,
    ToolPriority,
    ToolSelection,
)
from agent.tools.orchestrator import (
    ToolOrchestrator,
    get_tool_orchestrator,
    reset_tool_orchestrator,
)
from agent.tools.policies import DEFAULT_POLICY, PolicyEnforcer, ToolPolicy
from agent.tools.providers import (
    PolicyProvider,
    RecoveryProvider,
    ToolExecutorProvider,
    ToolRegistryProvider,
    ToolSelectorProvider,
)
from agent.tools.recovery import RecoveryHandler
from agent.tools.registry import ToolRegistry
from agent.tools.resolver import CapabilityResolver
from agent.tools.scheduler import ExecutionScheduler
from agent.tools.selector import ToolSelector

__all__ = [
    # capabilities
    "ToolCapabilityKind",
    "BUILT_IN_CAPABILITIES",
    # exceptions
    "ToolOrchestratorError",
    "RegistryError",
    "ToolNotFoundError",
    "ResolutionError",
    "SelectionError",
    "SchedulerError",
    "ExecutorError",
    "ToolTimeoutError",
    "ToolExecutionError",
    "RecoveryError",
    "PolicyViolationError",
    # models
    "Tool",
    "ToolCapability",
    "CapabilityRequirement",
    "ToolInvocation",
    "ToolSelection",
    "ToolExecution",
    "ToolExecutionResult",
    "ToolFailure",
    "RecoveryStrategy",
    "ToolMetrics",
    "ToolPriority",
    "ExecutionMode",
    "RecoveryAction",
    # policies
    "ToolPolicy",
    "DEFAULT_POLICY",
    "PolicyEnforcer",
    # components
    "ToolRegistry",
    "CapabilityResolver",
    "ToolSelector",
    "ExecutionScheduler",
    "ToolExecutor",
    "RecoveryHandler",
    "ToolMetricsCollector",
    # providers
    "ToolRegistryProvider",
    "ToolSelectorProvider",
    "ToolExecutorProvider",
    "RecoveryProvider",
    "PolicyProvider",
    # orchestrator
    "ToolOrchestrator",
    "get_tool_orchestrator",
    "reset_tool_orchestrator",
]

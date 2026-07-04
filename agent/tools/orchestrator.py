"""ToolOrchestrator: single entry point for every tool invocation.

Pipeline (ENABLE_TOOL_ORCHESTRATOR=true)
-----------------------------------------
1. PolicyEnforcer.enforce()         → block if policy disallows
2. ToolRegistry.lookup_by_name()    → Tool descriptor + callable + policy
3. ExecutionScheduler.schedule()    → ordered [ToolInvocation]
4. ToolExecutor.execute()           → ToolExecutionResult
5. RecoveryHandler.handle()         → RecoveryStrategy on failure (retry / alt / escalate)
6. EventBus.publish()               → 7 new EventType entries

When the manifest is absent (tool not registered), the orchestrator raises
ToolNotFoundError so call_tools can fall back to direct dispatch.

Singleton
---------
``get_tool_orchestrator()`` / ``reset_tool_orchestrator()`` mirror the existing
singleton pattern used by IndexManager and RunManager.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from agent.historian.bus import get_event_bus
from agent.historian.context import get_session_id
from agent.historian.events import Event, EventBus, EventType
from agent.tools.exceptions import (
    PolicyViolationError,
    ToolExecutionError,
    ToolNotFoundError,
    ToolTimeoutError,
)
from agent.tools.executor import ToolExecutor
from agent.tools.metrics import ToolMetricsCollector
from agent.tools.models import (
    RecoveryAction,
    ToolFailure,
    ToolInvocation,
    ToolMetrics,
)
from agent.tools.policies import DEFAULT_POLICY, PolicyEnforcer
from agent.tools.recovery import RecoveryHandler
from agent.tools.registry import ToolRegistry
from agent.tools.resolver import CapabilityResolver
from agent.tools.scheduler import ExecutionScheduler
from agent.tools.selector import ToolSelector

_TOOL_NAME = "tool_orchestrator"


class ToolOrchestrator:
    """Orchestrates tool selection, scheduling, execution, and recovery.

    All dependencies are injectable for testability.  When ``auto_register=True``
    (default), all tools from ``agent.agent_tools.TOOLS`` are registered on
    construction.  If that import fails the orchestrator still works — it will
    raise :class:`ToolNotFoundError` for unregistered tools, and ``call_tools``
    falls back to the legacy direct-dispatch path.
    """

    def __init__(
        self,
        *,
        registry:        ToolRegistry | None = None,
        resolver:        CapabilityResolver | None = None,
        selector:        ToolSelector | None = None,
        scheduler:       ExecutionScheduler | None = None,
        executor:        ToolExecutor | None = None,
        recovery:        RecoveryHandler | None = None,
        policy_enforcer: PolicyEnforcer | None = None,
        metrics:         ToolMetricsCollector | None = None,
        event_bus:       EventBus | None = None,
        session_id_provider: Callable[[], str] | None = None,
        auto_register:   bool = True,
    ) -> None:
        self._registry  = registry        or ToolRegistry()
        self._resolver  = resolver        or CapabilityResolver()
        self._selector  = selector        or ToolSelector()
        self._scheduler = scheduler       or ExecutionScheduler()
        self._executor  = executor        or ToolExecutor()
        self._recovery  = recovery        or RecoveryHandler()
        self._enforcer  = policy_enforcer or PolicyEnforcer()
        self._metrics   = metrics         or ToolMetricsCollector()
        self._bus       = event_bus       or get_event_bus()
        self._sid       = session_id_provider or get_session_id

        if auto_register:
            self._auto_register()

    # ── public API ─────────────────────────────────────────────────────────────

    def execute(
        self,
        tool_name: str,
        args: dict[str, Any],
        *,
        correlation_id: str = "",
        run_id: str | None = None,
        task_id: str | None = None,
    ) -> str:
        """Execute ``tool_name`` with ``args`` through the full pipeline.

        Returns the tool's string output.

        Raises:
            ToolNotFoundError:    Tool is not registered.
            PolicyViolationError: Policy blocks execution.
            ToolTimeoutError:     Execution exceeded the policy timeout.
            ToolExecutionError:   Any other execution-level failure not recovered.
        """
        tool = self._registry.lookup_by_name(tool_name)
        if tool is None:
            raise ToolNotFoundError(f"Tool '{tool_name}' is not registered in the registry.")

        policy      = self._registry.get_policy(tool_name) or DEFAULT_POLICY
        callable_fn = self._registry.get_callable(tool_name)

        invocation = ToolInvocation(
            tool_name=tool_name,
            args=dict(args),
            correlation_id=correlation_id,
            run_id=run_id,
            task_id=task_id,
        )

        # ── 1. Policy check ───────────────────────────────────────────────────
        try:
            self._enforcer.enforce(tool_name, invocation, policy)
        except PolicyViolationError as exc:
            self._emit(
                EventType.ToolPolicyRejected,
                tool_name=tool_name,
                invocation_id=invocation.invocation_id,
                reason=str(exc),
                correlation_id=correlation_id,
            )
            raise

        # ── 2. Selection / scheduling (pass-through for single invocation) ───
        self._metrics.record_invocation(tool_name)
        self._metrics.record_selection(tool_name)
        self._emit(
            EventType.ToolSelected,
            tool_name=tool_name,
            invocation_id=invocation.invocation_id,
            correlation_id=correlation_id,
        )

        scheduled = self._scheduler.schedule([invocation])
        inv = scheduled[0]

        # ── 3. Execute with recovery ──────────────────────────────────────────
        return self._execute_with_recovery(inv, callable_fn, policy)

    def get_registry(self) -> ToolRegistry:
        return self._registry

    def get_metrics(self) -> ToolMetricsCollector:
        return self._metrics

    def get_tool_metrics(self, tool_name: str) -> ToolMetrics:
        return self._metrics.build(tool_name)

    # ── internals ─────────────────────────────────────────────────────────────

    def _execute_with_recovery(
        self,
        invocation: ToolInvocation,
        callable_fn: Any,
        policy: Any,
        attempt: int = 0,
    ) -> str:
        self._emit(
            EventType.ToolExecutionStarted,
            tool_name=invocation.tool_name,
            invocation_id=invocation.invocation_id,
            attempt=attempt,
        )

        try:
            result = self._executor.execute(invocation, callable_fn, policy)
            self._metrics.record_duration(invocation.tool_name, result.duration_ms)
            self._emit(
                EventType.ToolExecutionCompleted,
                tool_name=invocation.tool_name,
                invocation_id=invocation.invocation_id,
                duration_ms=result.duration_ms,
                attempt=attempt,
            )
            return result.output

        except (ToolTimeoutError, ToolExecutionError) as exc:
            self._metrics.record_failure(invocation.tool_name)
            error_type = "timeout" if isinstance(exc, ToolTimeoutError) else "exception"
            retryable  = isinstance(exc, ToolExecutionError)

            failure = ToolFailure(
                invocation_id=invocation.invocation_id,
                tool_name=invocation.tool_name,
                error=str(exc),
                error_type=error_type,
                retryable=retryable,
            )
            self._emit(
                EventType.ToolExecutionFailed,
                tool_name=invocation.tool_name,
                invocation_id=invocation.invocation_id,
                error=str(exc),
                error_type=error_type,
                attempt=attempt,
            )

            strategy = self._recovery.handle(failure, self._registry)

            if strategy.action == RecoveryAction.Retry and attempt < strategy.max_attempts:
                self._metrics.record_retry(invocation.tool_name)
                return self._execute_with_recovery(invocation, callable_fn, policy, attempt + 1)

            if strategy.action == RecoveryAction.Alternative and strategy.alternative_tool:
                alt_callable = self._registry.get_callable(strategy.alternative_tool)
                if alt_callable is not None:
                    alt_policy = (
                        self._registry.get_policy(strategy.alternative_tool) or DEFAULT_POLICY
                    )
                    alt_inv = ToolInvocation(
                        tool_name=strategy.alternative_tool,
                        args=dict(invocation.args),
                        correlation_id=invocation.correlation_id,
                        run_id=invocation.run_id,
                        task_id=invocation.task_id,
                    )
                    alt_result = self._executor.execute(alt_inv, alt_callable, alt_policy)
                    self._metrics.record_fallback(invocation.tool_name)
                    self._emit(
                        EventType.ToolRecovered,
                        tool_name=invocation.tool_name,
                        alternative=strategy.alternative_tool,
                        invocation_id=invocation.invocation_id,
                    )
                    return alt_result.output

            raise exc

    def _auto_register(self) -> None:
        """Best-effort import of agent.agent_tools.TOOLS and registration."""
        try:
            from agent.agent_tools import TOOLS  # noqa: PLC0415
            self._registry.auto_register_from_list(TOOLS)
        except Exception:
            pass  # non-fatal: orchestrator still works for manually registered tools

    def _emit(self, event_type: EventType, **payload: Any) -> None:
        try:
            self._bus.publish(
                Event(
                    session_id=self._sid(),
                    tool_name=_TOOL_NAME,
                    event_type=event_type,
                    metadata=dict(payload),
                )
            )
        except Exception:
            pass  # event emission must never crash execution


# ── process-wide singleton ────────────────────────────────────────────────────

_orchestrator: ToolOrchestrator | None = None


def get_tool_orchestrator(**kwargs: Any) -> ToolOrchestrator:
    """Return the process-wide ToolOrchestrator, creating it on first call."""
    global _orchestrator
    if _orchestrator is None:
        _orchestrator = ToolOrchestrator(**kwargs)
    return _orchestrator


def reset_tool_orchestrator() -> None:
    """Drop the global ToolOrchestrator (for tests)."""
    global _orchestrator
    _orchestrator = None

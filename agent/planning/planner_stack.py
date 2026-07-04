"""PlannerStack — orchestrates the full planning pipeline for V2.1 Phase 3.

Wraps ``agent/planner.py`` (template generator) and adds structured intent
understanding, task DAGs, and an injectable ExecutionStrategy for RunManager.

Integration seam
----------------
PlannerStack creates a :class:`PlannerExecutionStrategy` that implements the
``ExecutionStrategy`` Protocol from ``agent/run_manager/execution.py``. Passing
this strategy to ``RunManager.execute(execution_strategy=...)`` lets the Planner
Stack own the lifecycle transitions without modifying RunManager.

    UI -> RunManager.execute(execution_strategy=PlannerExecutionStrategy)
              |
         PlannerExecutionStrategy.execute(run, manager, engine)
              |-- GoalPlanner.plan()           -> Goal
              |-- TaskDecomposer.decompose()   -> Tasks (DAG)
              |-- ExecutionPlanner.plan()      -> ExecutionPlan
              |-- SequentialScheduler.schedule() -> ordered Tasks
              |-- engine.run(run)              (LangGraph — unchanged)
              |-- ReflectionEngine.reflect()   -> Reflection
              `-- VerificationGate.evaluate()  -> PlannerDecision
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from agent.historian.bus import get_event_bus
from agent.historian.context import get_session_id
from agent.historian.events import Event, EventBus, EventType
from agent.planning.execution_planner import ExecutionPlanner
from agent.planning.goal_planner import GoalPlanner, PlannerProvider
from agent.planning.models import (
    ExecutionPlan,
    PlannerDecision,
    Reflection,
    TaskResult,
)
from agent.planning.recovery_planner import RecoveryPlanner, RecoveryProvider
from agent.planning.reflection import ReflectionEngine, ReflectionProvider
from agent.planning.scheduler import SchedulerProvider, SequentialScheduler
from agent.planning.task_decomposer import TaskDecomposer
from agent.planning.verification_gate import VerificationGate
from agent.repository.providers import RepositoryProvider

if TYPE_CHECKING:
    from agent.run_manager.execution import ExecutionEngine
    from agent.run_manager.manager import RunManager
    from agent.run_manager.models import Run

_TOOL_NAME = "planner_stack"


class PlannerStack:
    """Orchestrates goal normalization, task decomposition, and execution planning.

    All dependencies are injected via Protocols so the stack is testable without
    any I/O (no FAISS, SQLite, LangGraph, or Anthropic imports here).
    """

    def __init__(
        self,
        *,
        goal_planner: PlannerProvider | None = None,
        task_decomposer: TaskDecomposer | None = None,
        execution_planner: ExecutionPlanner | None = None,
        scheduler: SchedulerProvider | None = None,
        recovery_planner: RecoveryProvider | None = None,
        reflection_engine: ReflectionProvider | None = None,
        verification_gate: VerificationGate | None = None,
        event_bus: EventBus | None = None,
        session_id_provider: Callable[[], str] | None = None,
        repository_provider: RepositoryProvider | None = None,
    ) -> None:
        self._goal_planner      = goal_planner      or GoalPlanner()
        self._task_decomposer   = task_decomposer   or TaskDecomposer()
        self._execution_planner = execution_planner or ExecutionPlanner()
        self._scheduler         = scheduler         or SequentialScheduler()
        self._recovery_planner  = recovery_planner  or RecoveryPlanner()
        self._reflection_engine = reflection_engine or ReflectionEngine()
        self._verification_gate = verification_gate or VerificationGate()
        self._bus               = event_bus         or get_event_bus()
        self._session_id_provider = session_id_provider or get_session_id
        self._repository_provider = repository_provider  # None when flag is off

    # ── public API ───────────────────────────────────────────────────────────

    def plan(
        self,
        raw_input: str,
        *,
        correlation_id: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> ExecutionPlan:
        """Full pipeline: raw_input → Goal → Tasks → ExecutionPlan.

        Emits: PlanningStarted, GoalCreated, TasksDecomposed, ExecutionPlanCreated.
        """
        sid = self._session_id_provider()
        t0  = time.perf_counter()

        self._emit(sid, EventType.PlanningStarted, raw_input=raw_input[:200])

        goal = self._goal_planner.plan(
            raw_input, correlation_id=correlation_id, metadata=metadata
        )
        self._emit(
            sid, EventType.GoalCreated,
            goal_id=goal.goal_id,
            intent=goal.intent,
            context_purpose=goal.context_purpose,
            correlation_id=goal.correlation_id,
        )

        tasks = self._task_decomposer.decompose(goal)
        self._emit(
            sid, EventType.TasksDecomposed,
            goal_id=goal.goal_id,
            task_count=len(tasks),
            correlation_id=goal.correlation_id,
        )

        execution_plan = self._execution_planner.plan(goal, tasks)
        execution_plan = self._enrich_plan(execution_plan)
        elapsed_ms = (time.perf_counter() - t0) * 1000
        self._emit(
            sid, EventType.ExecutionPlanCreated,
            plan_id=execution_plan.plan_id,
            goal_id=goal.goal_id,
            task_count=len(tasks),
            risk_score=execution_plan.risk_score,
            planning_duration_ms=elapsed_ms,
            correlation_id=goal.correlation_id,
        )

        return execution_plan

    def reflect(
        self,
        plan: ExecutionPlan,
        results: tuple[TaskResult, ...],
    ) -> Reflection:
        """Reflect on execution results. Emits ReflectionCompleted."""
        sid = self._session_id_provider()
        reflection = self._reflection_engine.reflect(plan, results)
        self._emit(
            sid, EventType.ReflectionCompleted,
            plan_id=plan.plan_id,
            succeeded=reflection.succeeded,
            tasks_completed=reflection.tasks_completed,
            tasks_failed=reflection.tasks_failed,
            should_revise_plan=reflection.should_revise_plan,
            correlation_id=plan.correlation_id,
        )
        return reflection

    def verify(
        self,
        reflection: Reflection,
        plan: ExecutionPlan,
    ) -> PlannerDecision:
        """Evaluate whether to continue, retry, abort, or escalate.

        Emits VerificationGateEvaluated.
        """
        sid = self._session_id_provider()
        decision = self._verification_gate.evaluate(reflection, plan)
        self._emit(
            sid, EventType.VerificationGateEvaluated,
            plan_id=plan.plan_id,
            decision=decision.decision,
            reason=decision.reason,
            correlation_id=plan.correlation_id,
        )
        return decision

    def create_execution_strategy(
        self,
        raw_input: str,
        *,
        correlation_id: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> PlannerExecutionStrategy:
        """Return a RunManager-compatible ExecutionStrategy for this stack."""
        return PlannerExecutionStrategy(
            self, raw_input,
            correlation_id=correlation_id,
            metadata=metadata,
        )

    # ── internals ────────────────────────────────────────────────────────────

    def _enrich_plan(self, plan: ExecutionPlan) -> ExecutionPlan:
        """Merge repository intelligence into plan.metadata (best-effort, never throws)."""
        if self._repository_provider is None:
            return plan
        try:
            repo_map = self._repository_provider.get_repository_map()
            new_meta = {
                **plan.metadata,
                "repository_map": {
                    "map_id":        repo_map.map_id,
                    "total_files":   repo_map.total_files,
                    "total_symbols": repo_map.total_symbols,
                    "sections": [
                        {
                            "title":       s.title,
                            "description": s.description,
                            "files":       list(s.files),
                        }
                        for s in repo_map.sections
                    ],
                },
            }
            return plan.model_copy(update={"metadata": new_meta})
        except Exception:
            return plan

    def _emit(self, session_id: str, event_type: EventType, **payload: Any) -> None:
        try:
            self._bus.publish(
                Event(
                    session_id=session_id,
                    tool_name=_TOOL_NAME,
                    event_type=event_type,
                    metadata=dict(payload),
                )
            )
        except Exception:
            pass  # event emission must never crash planning


class PlannerExecutionStrategy:
    """ExecutionStrategy that drives RunManager state transitions via PlannerStack.

    Replaces :class:`~agent.run_manager.execution.DefaultExecutionStrategy` when
    ``ENABLE_PLANNER_STACK=true``. Owns all RunState transitions — RunManager
    remains untouched.

    Pass to ``RunManager.execute(execution_strategy=...)`` or
    ``RunManager.execute(executor=_engine, execution_strategy=strategy)``.
    """

    def __init__(
        self,
        planner: PlannerStack,
        raw_input: str,
        *,
        correlation_id: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> None:
        self._planner       = planner
        self._raw_input     = raw_input
        self._correlation_id = correlation_id
        self._metadata      = metadata

    def execute(
        self,
        run: Run,
        manager: RunManager,
        engine: ExecutionEngine,
    ) -> Any:
        from agent.run_manager.models import RunState

        token = manager.get_cancellation_token(run.run_id)

        # 1. Plan (emits events via PlannerStack)
        plan = self._planner.plan(
            self._raw_input,
            correlation_id=self._correlation_id or run.correlation_id,
            metadata=self._metadata,
        )

        # 2. Drive lifecycle — Planning → Retrieving → [engine] → Editing → Testing → Verifying
        manager.update_state(run.run_id, RunState.Planning,   reason="planner stack active")
        token.raise_if_cancelled()
        manager.update_state(run.run_id, RunState.Retrieving, reason="context retrieval phase")
        token.raise_if_cancelled()

        result = engine.run(run)

        for state in (RunState.Editing, RunState.Testing, RunState.Verifying):
            token.raise_if_cancelled()
            manager.update_state(run.run_id, state)

        # 3. Reflect + verify (synthetic results in Phase 3; real task results arrive later)
        reflection = self._planner.reflect(plan, ())
        self._planner.verify(reflection, plan)

        # 4. Transition to terminal Completed
        token.raise_if_cancelled()
        manager.update_state(run.run_id, RunState.Completed)

        return result


# ── process-wide singleton ────────────────────────────────────────────────────

_planner_stack: PlannerStack | None = None


def get_planner_stack(**kwargs: Any) -> PlannerStack:
    """Return the process-wide PlannerStack, creating it on first call.

    All keyword arguments are only used on the first call (subsequent calls
    return the existing instance). Reset via :func:`reset_planner_stack`
    between tests.
    """
    global _planner_stack
    if _planner_stack is None:
        _planner_stack = PlannerStack(**kwargs)
    return _planner_stack


def reset_planner_stack() -> None:
    """Drop the global PlannerStack (for tests)."""
    global _planner_stack
    _planner_stack = None

"""Public API for the Planner Stack (Architecture V2.1, Phase 3)."""

from __future__ import annotations

from agent.planning.exceptions import (
    CyclicDependencyError,
    ExecutionPlanError,
    GoalNormalizationError,
    PlannerError,
    RecoveryError,
    TaskDecompositionError,
    VerificationError,
)
from agent.planning.execution_planner import ExecutionPlanner
from agent.planning.goal_planner import GoalPlanner, PlannerProvider
from agent.planning.models import (
    ExecutionPlan,
    Goal,
    PlannerDecision,
    PlannerMetrics,
    PlanStatus,
    RecoveryPlan,
    Reflection,
    Task,
    TaskDependency,
    TaskResult,
    TaskStatus,
    TaskType,
)
from agent.planning.planner_stack import (
    PlannerExecutionStrategy,
    PlannerStack,
    get_planner_stack,
    reset_planner_stack,
)
from agent.planning.recovery_planner import RecoveryPlanner, RecoveryProvider
from agent.planning.reflection import ReflectionEngine, ReflectionProvider
from agent.planning.scheduler import SchedulerProvider, SequentialScheduler
from agent.planning.task_decomposer import TaskDecomposer
from agent.planning.validators import validate_dag, validate_execution_plan, validate_goal
from agent.planning.verification_gate import ABORT, CONTINUE, ESCALATE, RETRY, VerificationGate

__all__ = [
    # Exceptions
    "PlannerError",
    "GoalNormalizationError",
    "TaskDecompositionError",
    "CyclicDependencyError",
    "ExecutionPlanError",
    "RecoveryError",
    "VerificationError",
    # Models / enums
    "Goal",
    "Task",
    "TaskDependency",
    "TaskResult",
    "ExecutionPlan",
    "PlannerDecision",
    "RecoveryPlan",
    "Reflection",
    "PlannerMetrics",
    "TaskStatus",
    "TaskType",
    "PlanStatus",
    # Protocols
    "PlannerProvider",
    "SchedulerProvider",
    "ReflectionProvider",
    "RecoveryProvider",
    # Components
    "GoalPlanner",
    "TaskDecomposer",
    "ExecutionPlanner",
    "SequentialScheduler",
    "RecoveryPlanner",
    "ReflectionEngine",
    "VerificationGate",
    "PlannerExecutionStrategy",
    # Gate constants
    "CONTINUE",
    "RETRY",
    "ABORT",
    "ESCALATE",
    # Stack + singleton
    "PlannerStack",
    "get_planner_stack",
    "reset_planner_stack",
    # Validators
    "validate_dag",
    "validate_goal",
    "validate_execution_plan",
]

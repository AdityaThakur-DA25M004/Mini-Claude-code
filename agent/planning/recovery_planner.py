"""RecoveryPlanner: generate deterministic fallback plans when tasks fail.

The planner never crashes — it always returns a RecoveryPlan with a valid
strategy. The strategy is determined by task type and attempt count.
"""

from __future__ import annotations

import time
from typing import Protocol, runtime_checkable

from agent.planning.models import ExecutionPlan, Goal, RecoveryPlan, Task, TaskType


# Default recovery strategy per task type.
_STRATEGIES: dict[TaskType, str] = {
    TaskType.Locate:   "alternative",
    TaskType.Read:     "retry",
    TaskType.Edit:     "retry",
    TaskType.Test:     "retry",
    TaskType.Review:   "skip",
    TaskType.Verify:   "abort",
    TaskType.Generate: "retry",
    TaskType.Retrieve: "alternative",
}

MAX_ATTEMPTS = 3


@runtime_checkable
class RecoveryProvider(Protocol):
    """Injectable recovery strategy for PlannerStack."""

    def recover(
        self,
        goal: Goal,
        plan: ExecutionPlan,
        failed_task: Task,
        attempt: int,
    ) -> RecoveryPlan: ...


class RecoveryPlanner:
    """Generates fallback plans based on failure patterns.

    Primary strategies per task type:
    - Locate / Retrieve → alternative (try a different retrieval approach)
    - Edit / Test / Generate → retry (same task, another attempt)
    - Review → skip (non-critical, can continue without)
    - Verify → abort (verification failure is unrecoverable)

    Any task that exceeds ``MAX_ATTEMPTS`` automatically becomes ``"abort"``.
    """

    def recover(
        self,
        goal: Goal,
        plan: ExecutionPlan,
        failed_task: Task,
        attempt: int,
    ) -> RecoveryPlan:
        if attempt >= MAX_ATTEMPTS:
            strategy = "abort"
        else:
            strategy = _STRATEGIES.get(failed_task.task_type, "retry")

        return RecoveryPlan(
            goal_id=goal.goal_id,
            correlation_id=goal.correlation_id,
            failed_task_id=failed_task.task_id,
            strategy=strategy,
            alternative_tasks=(),
            max_attempts=MAX_ATTEMPTS,
            created_at=time.time(),
        )

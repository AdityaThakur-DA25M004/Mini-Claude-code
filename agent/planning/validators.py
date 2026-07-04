"""Pure validation functions for Planner Stack models (no I/O)."""

from __future__ import annotations

from collections import defaultdict, deque
from collections.abc import Sequence

from agent.planning.exceptions import (
    CyclicDependencyError,
    ExecutionPlanError,
    GoalNormalizationError,
)
from agent.planning.models import ExecutionPlan, Goal, Task


def validate_dag(tasks: Sequence[Task]) -> None:
    """Raise :class:`CyclicDependencyError` if tasks contain a dependency cycle.

    Uses Kahn's topological-sort algorithm: if the number of visited nodes is
    less than the total, a cycle exists.
    """
    task_ids = {t.task_id for t in tasks}
    in_degree: dict[str, int] = {t.task_id: 0 for t in tasks}
    dependents: dict[str, list[str]] = defaultdict(list)

    for task in tasks:
        for dep in task.depends_on:
            if dep in task_ids:
                in_degree[task.task_id] += 1
                dependents[dep].append(task.task_id)

    queue = deque(tid for tid, deg in in_degree.items() if deg == 0)
    visited = 0
    while queue:
        tid = queue.popleft()
        visited += 1
        for downstream in dependents[tid]:
            in_degree[downstream] -= 1
            if in_degree[downstream] == 0:
                queue.append(downstream)

    if visited != len(tasks):
        cycle = [tid for tid, deg in in_degree.items() if deg > 0]
        raise CyclicDependencyError(cycle)


def validate_goal(goal: Goal) -> None:
    """Raise :class:`GoalNormalizationError` if goal fields are logically invalid."""
    if not goal.raw_input.strip():
        raise GoalNormalizationError("raw_input must not be empty")
    if not goal.normalized.strip():
        raise GoalNormalizationError("normalized must not be empty")
    if not goal.intent:
        raise GoalNormalizationError("intent must not be empty")


def validate_execution_plan(plan: ExecutionPlan) -> None:
    """Raise :class:`ExecutionPlanError` if the plan is internally inconsistent."""
    task_ids = {t.task_id for t in plan.tasks}
    for tid in plan.execution_order:
        if tid not in task_ids:
            raise ExecutionPlanError(
                f"execution_order references unknown task_id {tid!r}"
            )
    validate_dag(list(plan.tasks))

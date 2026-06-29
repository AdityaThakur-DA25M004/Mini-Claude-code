"""ExecutionPlanner: convert Tasks into an ordered, risk-scored ExecutionPlan."""

from __future__ import annotations

import time
from collections import defaultdict, deque

from agent.planning.exceptions import ExecutionPlanError
from agent.planning.models import ExecutionPlan, Goal, PlanStatus, Task
from agent.planning.validators import validate_dag


class ExecutionPlanner:
    """Converts a tuple of Tasks into an immutable ExecutionPlan.

    Responsibilities:
    - Topological ordering of tasks (Kahn's algorithm, preserving insertion order
      for tasks at the same depth)
    - Risk score: max of individual task risk_scores
    - Token estimate: sum of individual task estimated_tokens
    - Marks status Ready if validation passes; raises ExecutionPlanError if not
    """

    def plan(self, goal: Goal, tasks: tuple[Task, ...]) -> ExecutionPlan:
        """Return an immutable ExecutionPlan for the given Goal and Tasks."""
        if not tasks:
            return ExecutionPlan(
                goal_id=goal.goal_id,
                correlation_id=goal.correlation_id,
                status=PlanStatus.Ready,
                tasks=(),
                execution_order=(),
                created_at=time.time(),
            )

        try:
            validate_dag(list(tasks))
        except Exception as exc:
            raise ExecutionPlanError(f"Task DAG is invalid: {exc}") from exc

        ordered = self._topological_sort(tasks)
        risk    = max(t.risk_score for t in tasks)
        tokens  = sum(t.estimated_tokens for t in tasks)

        return ExecutionPlan(
            goal_id=goal.goal_id,
            correlation_id=goal.correlation_id,
            status=PlanStatus.Ready,
            tasks=tasks,
            execution_order=tuple(t.task_id for t in ordered),
            parallelizable=(),
            estimated_total_tokens=tokens,
            estimated_cost_usd=0.0,
            risk_score=risk,
            created_at=time.time(),
        )

    def _topological_sort(self, tasks: tuple[Task, ...]) -> list[Task]:
        """Kahn's algorithm — stable within same in-degree (preserves insertion order)."""
        task_list = list(tasks)
        task_map  = {t.task_id: t for t in task_list}
        task_ids  = set(task_map)
        index_of  = {t.task_id: i for i, t in enumerate(task_list)}

        in_degree:  dict[str, int]        = {tid: 0 for tid in task_ids}
        dependents: dict[str, list[str]]  = defaultdict(list)

        for task in tasks:
            for dep in task.depends_on:
                if dep in task_ids:
                    in_degree[task.task_id] += 1
                    dependents[dep].append(task.task_id)

        # Seed queue with zero-in-degree nodes in insertion order.
        queue = deque(
            sorted(
                (tid for tid, deg in in_degree.items() if deg == 0),
                key=lambda tid: index_of[tid],
            )
        )
        result: list[Task] = []
        while queue:
            tid = queue.popleft()
            result.append(task_map[tid])
            for downstream in sorted(dependents[tid], key=lambda x: index_of[x]):
                in_degree[downstream] -= 1
                if in_degree[downstream] == 0:
                    queue.append(downstream)

        return result

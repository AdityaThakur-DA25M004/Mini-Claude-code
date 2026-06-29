"""Scheduler: converts an ExecutionPlan into an ordered Task sequence.

Phase 3 implements sequential scheduling only. The :class:`SchedulerProvider`
Protocol is the extension point for future parallel scheduling without changing
the PlannerStack interface.

The scheduler does NOT execute tasks — it only returns the ordered sequence.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from agent.planning.models import ExecutionPlan, Task


@runtime_checkable
class SchedulerProvider(Protocol):
    """Injectable scheduling strategy for PlannerStack."""

    def schedule(self, plan: ExecutionPlan) -> tuple[Task, ...]: ...


class SequentialScheduler:
    """Returns tasks in the topological order recorded in ``plan.execution_order``.

    Represents future parallel execution: the ``parallelizable`` field on
    ExecutionPlan marks task groups that *could* run concurrently, but this
    scheduler always returns a flat, ordered sequence.
    """

    def schedule(self, plan: ExecutionPlan) -> tuple[Task, ...]:
        task_map = {t.task_id: t for t in plan.tasks}
        return tuple(
            task_map[tid]
            for tid in plan.execution_order
            if tid in task_map
        )

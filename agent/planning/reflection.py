"""ReflectionEngine: deterministic post-execution reflection (no LLM calls).

Answers three questions purely from TaskResult data:
  - Did the plan succeed?
  - Were tasks skipped?
  - Should the plan be revised? Should verification re-run?
"""

from __future__ import annotations

import time
from typing import Protocol, runtime_checkable

from agent.planning.models import (
    ExecutionPlan,
    Reflection,
    TaskResult,
    TaskStatus,
    TaskType,
)


@runtime_checkable
class ReflectionProvider(Protocol):
    """Injectable reflection strategy for PlannerStack."""

    def reflect(
        self,
        plan: ExecutionPlan,
        results: tuple[TaskResult, ...],
    ) -> Reflection: ...


class ReflectionEngine:
    """Deterministic reflection — no LLM, no I/O.

    Rules:
    - succeeded      → zero failures (or no tasks at all)
    - should_revise  → some (not all) tasks failed — partial failure is recoverable
    - should_rerun   → a Verify-type task failed
    """

    def reflect(
        self,
        plan: ExecutionPlan,
        results: tuple[TaskResult, ...],
    ) -> Reflection:
        completed = sum(1 for r in results if r.status is TaskStatus.Completed)
        failed    = sum(1 for r in results if r.status is TaskStatus.Failed)
        skipped   = sum(1 for r in results if r.status is TaskStatus.Skipped)
        total     = len(results) if results else len(plan.tasks)

        # No results provided → nothing failed; treat as trivially succeeded.
        succeeded     = not results or (failed == 0 and (completed > 0 or total == 0))
        should_revise = failed > 0 and failed < total

        verify_ids = {t.task_id for t in plan.tasks if t.task_type is TaskType.Verify}
        should_rerun = any(
            r.status is TaskStatus.Failed and r.task_id in verify_ids
            for r in results
        )

        return Reflection(
            correlation_id=plan.correlation_id,
            plan_id=plan.plan_id,
            succeeded=succeeded,
            tasks_completed=completed,
            tasks_skipped=skipped,
            tasks_failed=failed,
            should_revise_plan=should_revise,
            should_rerun_verification=should_rerun,
            summary=self._summarize(succeeded, completed, failed, skipped, total),
            created_at=time.time(),
        )

    def _summarize(
        self,
        succeeded: bool,
        completed: int,
        failed: int,
        skipped: int,
        total: int,
    ) -> str:
        if total == 0:
            return "No tasks to reflect on."
        if succeeded:
            return f"All {completed} task(s) completed successfully."
        parts = []
        if completed:
            parts.append(f"{completed} completed")
        if failed:
            parts.append(f"{failed} failed")
        if skipped:
            parts.append(f"{skipped} skipped")
        return "Plan partially executed: " + ", ".join(parts) + "."

"""ExecutionScheduler: order tool invocations for sequential execution.

The scheduler decides execution *order* but never executes.  For Phase 5 the
only supported mode is Sequential; Parallel and Batch are reserved for future
phases without requiring a breaking API change.
"""

from __future__ import annotations

from agent.tools.exceptions import SchedulerError
from agent.tools.models import ExecutionMode, ToolInvocation, ToolPriority

_PRIORITY_ORDER: dict[ToolPriority, int] = {p: i for i, p in enumerate(ToolPriority)}


class ExecutionScheduler:
    """Orders :class:`ToolInvocation` objects for the executor.

    Target: scheduling <2 ms for batches of ≤ 100 invocations.
    """

    def schedule(
        self,
        invocations: list[ToolInvocation],
        mode: ExecutionMode = ExecutionMode.Sequential,
    ) -> list[ToolInvocation]:
        """Return ``invocations`` in execution order.

        Sequential mode: preserves the LLM-supplied order (the model already
        serialised them for us).  A future priority-aware mode can reorder by
        ``ToolInvocation.priority`` once that field is added.

        Raises :class:`SchedulerError` for unsupported modes.
        """
        if mode not in (ExecutionMode.Sequential, ExecutionMode.Parallel, ExecutionMode.Batch):
            raise SchedulerError(f"Unsupported execution mode: {mode}")

        if mode in (ExecutionMode.Parallel, ExecutionMode.Batch):
            raise SchedulerError(
                f"ExecutionMode.{mode.value} is reserved for a future phase. "
                "Use ExecutionMode.Sequential."
            )

        return list(invocations)

    def coalesce(self, invocations: list[ToolInvocation]) -> list[ToolInvocation]:
        """Remove duplicate invocations (same tool_name + identical args).

        Preserves the order of first occurrence.
        """
        seen: set[tuple[str, str]] = set()
        result: list[ToolInvocation] = []
        for inv in invocations:
            key = (inv.tool_name, str(sorted(inv.args.items())))
            if key not in seen:
                seen.add(key)
                result.append(inv)
        return result

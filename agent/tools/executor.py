"""ToolExecutor: run a selected tool with timeout, logging, and structured results.

No retry logic lives here — that belongs to RecoveryHandler.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

from agent.tools.exceptions import ToolExecutionError, ToolTimeoutError
from agent.tools.models import ToolExecution, ToolExecutionResult, ToolInvocation
from agent.tools.policies import ToolPolicy


class ToolExecutor:
    """Executes a :class:`ToolInvocation` via a plain callable.

    Responsibilities:
    - Enforce the per-policy timeout (ThreadPoolExecutor when ``> 0``).
    - Wrap raw exceptions in :class:`ToolExecutionError`.
    - Return a frozen :class:`ToolExecutionResult`.
    - No retry logic — that belongs to :class:`RecoveryHandler`.
    """

    def execute(
        self,
        invocation: ToolInvocation,
        callable: Callable[..., Any],
        policy: ToolPolicy,
    ) -> ToolExecutionResult:
        """Run ``callable`` with ``invocation.args`` and return the result.

        Raises:
            ToolTimeoutError: if execution exceeds ``policy.max_execution_time_s``.
            ToolExecutionError: for any other exception during execution.
        """
        t0 = time.perf_counter()
        execution_id = ToolExecution(
            invocation_id=invocation.invocation_id,
            tool_name=invocation.tool_name,
        ).execution_id

        timeout = policy.max_execution_time_s if policy.max_execution_time_s > 0 else None

        try:
            output = self._invoke(callable, invocation.args, timeout=timeout)
        except ToolTimeoutError:
            raise
        except Exception as exc:
            raise ToolExecutionError(
                f"Tool '{invocation.tool_name}' raised {type(exc).__name__}: {exc}"
            ) from exc

        elapsed_ms = (time.perf_counter() - t0) * 1000
        return ToolExecutionResult(
            execution_id=execution_id,
            invocation_id=invocation.invocation_id,
            tool_name=invocation.tool_name,
            output=str(output),
            success=True,
            duration_ms=elapsed_ms,
            policy_checked=True,
        )

    # ── internals ─────────────────────────────────────────────────────────────

    @staticmethod
    def _invoke(
        callable: Callable[..., Any],
        args: dict[str, Any],
        timeout: float | None = None,
    ) -> Any:
        """Call ``callable`` with ``args``, optionally enforcing ``timeout`` seconds."""
        if timeout is None:
            return (
                callable.invoke(args)
                if hasattr(callable, "invoke")
                else callable(**args)
            )

        import concurrent.futures

        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            if hasattr(callable, "invoke"):
                future = pool.submit(callable.invoke, args)
            else:
                future = pool.submit(callable, **args)
            try:
                return future.result(timeout=timeout)
            except concurrent.futures.TimeoutError as err:
                raise ToolTimeoutError(
                    f"Execution timed out after {timeout:.1f}s"
                ) from err

"""ToolMetricsCollector: accumulate per-tool usage and latency metrics."""

from __future__ import annotations

from collections import defaultdict

from agent.tools.models import ToolMetrics


class _ToolStats:
    __slots__ = (
        "invocation_count",
        "failure_count",
        "retry_count",
        "fallback_count",
        "selection_count",
        "durations_ms",
    )

    def __init__(self) -> None:
        self.invocation_count: int = 0
        self.failure_count: int = 0
        self.retry_count: int = 0
        self.fallback_count: int = 0
        self.selection_count: int = 0
        self.durations_ms: list[float] = []


class ToolMetricsCollector:
    """Mutable accumulator that builds frozen :class:`ToolMetrics` snapshots.

    Mirrors the ``IndexMetricsCollector`` pattern from Phase 4B.
    """

    def __init__(self) -> None:
        self._data: dict[str, _ToolStats] = defaultdict(_ToolStats)

    # ── increment helpers ─────────────────────────────────────────────────────

    def record_invocation(self, tool_name: str) -> None:
        self._data[tool_name].invocation_count += 1

    def record_failure(self, tool_name: str) -> None:
        self._data[tool_name].failure_count += 1

    def record_retry(self, tool_name: str) -> None:
        self._data[tool_name].retry_count += 1

    def record_fallback(self, tool_name: str) -> None:
        self._data[tool_name].fallback_count += 1

    def record_selection(self, tool_name: str) -> None:
        self._data[tool_name].selection_count += 1

    def record_duration(self, tool_name: str, duration_ms: float) -> None:
        self._data[tool_name].durations_ms.append(duration_ms)

    # ── snapshot builders ─────────────────────────────────────────────────────

    def build(self, tool_name: str) -> ToolMetrics:
        """Return a frozen :class:`ToolMetrics` snapshot for ``tool_name``."""
        s = self._data.get(tool_name)
        if s is None:
            return ToolMetrics(tool_name=tool_name)
        total = sum(s.durations_ms)
        avg   = total / len(s.durations_ms) if s.durations_ms else 0.0
        return ToolMetrics(
            tool_name=tool_name,
            invocation_count=s.invocation_count,
            failure_count=s.failure_count,
            retry_count=s.retry_count,
            fallback_count=s.fallback_count,
            selection_count=s.selection_count,
            total_duration_ms=total,
            avg_duration_ms=avg,
        )

    def all_metrics(self) -> list[ToolMetrics]:
        """Return a snapshot for every tool that has been recorded."""
        return [self.build(name) for name in self._data]

    def reset(self) -> None:
        """Clear all accumulated data (useful between tests)."""
        self._data.clear()

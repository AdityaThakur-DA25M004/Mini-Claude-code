"""Benchmark runner — sweep tasks × modes and aggregate the results.

For each (task, mode) cell the runner:

1. Applies the mode's feature flags to the live settings (``apply_mode``).
2. Runs the task via the injected executor, capturing Historian events.
3. Extracts :class:`BenchmarkMetrics` from those events.
4. Emits a Historian ``BenchmarkModeCompleted`` event (telemetry integration).

Results are folded into per-task comparisons and per-mode aggregates (means +
deltas versus the baseline mode). A ``BenchmarkStarted``/``BenchmarkCompleted``
pair brackets the whole sweep on the same EventBus every subsystem uses.

The executor is injectable, so the runner (and everything downstream) is fully
testable offline: tests pass a fake executor that emits synthetic events.
"""

from __future__ import annotations

import uuid
from collections import defaultdict

from agent.historian.bus import get_event_bus
from agent.historian.events import Event, EventType
from benchmark.executor import Executor, default_executor
from benchmark.metrics import extract_metrics
from benchmark.models import (
    BenchmarkMetrics,
    BenchmarkReport,
    ModeAggregate,
    ModeRunResult,
    TaskComparison,
)
from benchmark.modes import BASELINE_MODE, ExecutionMode, apply_mode, list_modes
from evaluation.models import EvalTask
from utils.logger import get_logger

logger = get_logger(__name__)


class BenchmarkRunner:
    """Runs a suite of tasks across execution modes and aggregates metrics."""

    def __init__(self, executor: Executor | None = None, *, publish: bool = True) -> None:
        self._executor = executor or default_executor
        self._publish = publish

    # ── public API ───────────────────────────────────────────────────────────

    def run(
        self,
        tasks: list[EvalTask],
        modes: list[ExecutionMode] | None = None,
        *,
        suite: str = "",
        benchmark_id: str | None = None,
    ) -> BenchmarkReport:
        """Run every *task* under every *mode*; return an aggregated report."""
        modes = modes or list_modes()
        bench_id = benchmark_id or f"bench_{uuid.uuid4().hex[:12]}"
        self._emit(EventType.BenchmarkStarted, bench_id, {
            "suite": suite,
            "modes": [m.name for m in modes],
            "tasks": [t.id for t in tasks],
        })

        results: list[ModeRunResult] = []
        for task in tasks:
            for mode in modes:
                results.append(self._run_cell(task, mode, bench_id))

        report = BenchmarkReport(
            benchmark_id=bench_id,
            suite=suite,
            modes=[m.name for m in modes],
            task_ids=[t.id for t in tasks],
            baseline_mode=BASELINE_MODE,
            results=results,
            comparisons=_build_comparisons(tasks, results),
            aggregates=aggregate(results, [m.name for m in modes], BASELINE_MODE),
        )
        self._emit(EventType.BenchmarkCompleted, bench_id, {
            "suite": suite,
            "runs": len(results),
            "modes": report.modes,
            "aggregates": {
                a.mode: {"success_rate": a.success_rate, **a.means}
                for a in report.aggregates
            },
        })
        return report

    def run_task(
        self, task: EvalTask, modes: list[ExecutionMode] | None = None,
        *, benchmark_id: str | None = None,
    ) -> BenchmarkReport:
        """Convenience: run a single task across modes."""
        return self.run([task], modes, benchmark_id=benchmark_id)

    # ── internals ────────────────────────────────────────────────────────────

    def _run_cell(
        self, task: EvalTask, mode: ExecutionMode, bench_id: str
    ) -> ModeRunResult:
        run_id = f"{bench_id}_{task.id[:20]}_{mode.name}"
        logger.info("benchmark_cell", task=task.id, mode=mode.name)
        try:
            with apply_mode(mode):
                events, outcome = self._executor(task, mode, run_id)
            metrics = extract_metrics(events, outcome)
            success, error = outcome.success, outcome.error
        except Exception as exc:  # noqa: BLE001 - one bad cell must not sink the sweep
            logger.warning("benchmark_cell_failed", task=task.id, mode=mode.name, error=str(exc))
            metrics = BenchmarkMetrics()
            success, error = False, str(exc)

        result = ModeRunResult(
            task_id=task.id,
            task_category=task.category,
            mode=mode.name,
            run_id=run_id,
            success=success,
            error=error,
            enabled_flags=mode.enabled_flags(),
            metrics=metrics,
        )
        self._emit(EventType.BenchmarkModeCompleted, bench_id, {
            "task_id": task.id,
            "mode": mode.name,
            "success": success,
            "metrics": metrics.to_dict(),
        })
        return result

    def _emit(self, event_type: EventType, session_id: str, metadata: dict) -> None:
        if not self._publish:
            return
        try:
            get_event_bus().publish(Event(
                session_id=session_id,
                tool_name="benchmark",
                event_type=event_type,
                metadata=metadata,
            ))
        except Exception:  # pragma: no cover - telemetry must never crash a run
            pass


# ── aggregation (pure) ──────────────────────────────────────────────────────────


def _build_comparisons(
    tasks: list[EvalTask], results: list[ModeRunResult]
) -> list[TaskComparison]:
    by_task: dict[str, list[ModeRunResult]] = defaultdict(list)
    for r in results:
        by_task[r.task_id].append(r)
    comparisons = []
    for task in tasks:
        comparisons.append(TaskComparison(
            task_id=task.id,
            task_category=task.category,
            results=by_task.get(task.id, []),
        ))
    return comparisons


def aggregate(
    results: list[ModeRunResult], modes: list[str], baseline_mode: str
) -> list[ModeAggregate]:
    """Mean each numeric metric per mode; add deltas versus the baseline mode."""
    fields = BenchmarkMetrics.numeric_fields()
    by_mode: dict[str, list[ModeRunResult]] = defaultdict(list)
    for r in results:
        by_mode[r.mode].append(r)

    def means_for(mode: str) -> dict[str, float | None]:
        rows = by_mode.get(mode, [])
        out: dict[str, float | None] = {}
        for f in fields:
            # Skip None (unmeasured) values; the mean is None if all runs are None,
            # so an absent signal never dilutes to a misleading 0.0.
            vals = [
                float(v)
                for row in rows
                if (v := getattr(row.metrics, f)) is not None
            ]
            out[f] = round(sum(vals) / len(vals), 4) if vals else None
        return out

    baseline_means = means_for(baseline_mode)
    aggregates: list[ModeAggregate] = []
    for mode in modes:
        rows = by_mode.get(mode, [])
        means = means_for(mode)
        deltas: dict[str, float] = {}
        if mode != baseline_mode:
            for f in fields:
                mv, bv = means.get(f), baseline_means.get(f)
                if mv is not None and bv is not None:
                    deltas[f] = round(mv - bv, 4)
        success_rate = (
            round(sum(1 for r in rows if r.success) / len(rows), 4) if rows else 0.0
        )
        aggregates.append(ModeAggregate(
            mode=mode,
            runs=len(rows),
            success_rate=success_rate,
            means=means,
            deltas_vs_baseline=deltas,
        ))
    return aggregates

"""Production-grade benchmark framework.

Compares agent execution modes (baseline, reasoning loop, repository advisor,
review agent, full pipeline) across a suite of evaluation tasks, capturing
Execution / Efficiency / Reasoning / Repository metrics from existing Historian
telemetry. Produces JSON / Markdown / HTML / CSV reports and supports benchmark
suites, regression testing, historical comparison, and trend visualization.

Nothing here reimplements the agent subsystems — it toggles the ``ENABLE_*``
flags that already gate them and reads the events they already publish. Backward
compatible and fully offline-testable via an injectable executor.
"""

from __future__ import annotations

from benchmark.history import HistoryStore, build_trends, check_regressions
from benchmark.metrics import RunOutcome, extract_metrics
from benchmark.models import (
    BenchmarkMetrics,
    BenchmarkReport,
    ModeAggregate,
    ModeRunResult,
    RegressionReport,
    TaskComparison,
    TrendSeries,
)
from benchmark.modes import (
    MODES,
    ExecutionMode,
    apply_mode,
    get_mode,
    list_modes,
    resolve_modes,
)
from benchmark.runner import BenchmarkRunner, aggregate
from benchmark.suite import BenchmarkSuite, list_suites, load_suite

__all__ = [
    "BenchmarkRunner",
    "BenchmarkReport",
    "BenchmarkMetrics",
    "BenchmarkSuite",
    "ExecutionMode",
    "ModeRunResult",
    "ModeAggregate",
    "TaskComparison",
    "RegressionReport",
    "TrendSeries",
    "RunOutcome",
    "HistoryStore",
    "MODES",
    "apply_mode",
    "get_mode",
    "list_modes",
    "resolve_modes",
    "aggregate",
    "extract_metrics",
    "check_regressions",
    "build_trends",
    "list_suites",
    "load_suite",
]

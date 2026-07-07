"""Historical persistence, regression testing, and trend building.

Every benchmark run is appended to a history directory (one JSON per run) so
results are comparable over time. From that history the module provides:

* **regression testing** — compare a run to a stored baseline and flag any metric
  that moved beyond a tolerance in the wrong direction (``check_regressions``).
* **historical comparison** — load prior runs and diff aggregates.
* **trend visualization** — build per-mode/per-metric series
  (:class:`TrendSeries`) that :mod:`benchmark.report` renders as sparklines.

A baseline is just a saved benchmark JSON; ``promote_baseline`` copies the latest
run to ``baseline.json`` so CI can gate on "no regression versus baseline".
"""

from __future__ import annotations

import json
from pathlib import Path

from benchmark.models import (
    BenchmarkReport,
    RegressionFinding,
    RegressionReport,
    TrendPoint,
    TrendSeries,
)
from benchmark.report import LOWER_IS_BETTER

DEFAULT_HISTORY_DIR = Path("runs") / "benchmarks"

# Default per-metric tolerance (absolute) below which a change is noise.
DEFAULT_TOLERANCES: dict[str, float] = {
    "task_success": 0.001,
    "correctness": 0.001,
    "task_completion": 0.05,
    "latency_ms": 1e9,          # latency is environment-sensitive; ignore by default
    "total_tokens": 0.15,       # relative (see _tolerance_for)
    "estimated_cost": 1e9,
    "tool_calls": 1.0,
    "duplicate_tool_calls": 1.0,
    "confidence_calibration": 0.05,
    "evidence_quality": 0.05,
    "repository_coverage": 0.05,
    "review_findings": 1.0,
    "verification_failures": 0.5,
}
_DEFAULT_TOLERANCE = 0.05


class HistoryStore:
    """Append-only store of benchmark runs on disk."""

    def __init__(self, history_dir: Path = DEFAULT_HISTORY_DIR) -> None:
        self._dir = history_dir
        self._runs = history_dir / "history"

    @property
    def directory(self) -> Path:
        return self._dir

    def save(self, report: BenchmarkReport) -> Path:
        """Persist *report* and refresh ``latest.json``. Returns the run path."""
        self._runs.mkdir(parents=True, exist_ok=True)
        path = self._runs / f"{report.benchmark_id}.json"
        payload = json.dumps(report.model_dump(), indent=2, default=str)
        path.write_text(payload, encoding="utf-8")
        (self._dir / "latest.json").write_text(payload, encoding="utf-8")
        return path

    def load(self, benchmark_id: str) -> BenchmarkReport:
        path = self._runs / f"{benchmark_id}.json"
        return BenchmarkReport(**json.loads(path.read_text(encoding="utf-8")))

    def load_all(self) -> list[BenchmarkReport]:
        """All stored runs, oldest first (by created_at)."""
        if not self._runs.is_dir():
            return []
        reports: list[BenchmarkReport] = []
        for p in self._runs.glob("*.json"):
            try:
                reports.append(BenchmarkReport(**json.loads(p.read_text(encoding="utf-8"))))
            except Exception:
                continue
        return sorted(reports, key=lambda r: r.created_at)

    def latest(self) -> BenchmarkReport | None:
        path = self._dir / "latest.json"
        if not path.is_file():
            runs = self.load_all()
            return runs[-1] if runs else None
        return BenchmarkReport(**json.loads(path.read_text(encoding="utf-8")))

    def promote_baseline(self, report: BenchmarkReport) -> Path:
        """Copy *report* to ``baseline.json`` (the regression reference)."""
        self._dir.mkdir(parents=True, exist_ok=True)
        path = self._dir / "baseline.json"
        path.write_text(json.dumps(report.model_dump(), indent=2, default=str), encoding="utf-8")
        return path

    def baseline(self) -> BenchmarkReport | None:
        path = self._dir / "baseline.json"
        if not path.is_file():
            return None
        return BenchmarkReport(**json.loads(path.read_text(encoding="utf-8")))


# ── regression testing ──────────────────────────────────────────────────────────


def _tolerance_for(metric: str, tolerances: dict[str, float]) -> float:
    return tolerances.get(metric, _DEFAULT_TOLERANCE)


def check_regressions(
    current: BenchmarkReport,
    baseline: BenchmarkReport,
    *,
    tolerances: dict[str, float] | None = None,
    metrics: list[str] | None = None,
) -> RegressionReport:
    """Flag metrics that moved beyond tolerance versus *baseline*, per mode.

    A change is a *regression* when it moves in the worse direction (respecting
    :data:`benchmark.report.LOWER_IS_BETTER`) by more than the metric's
    tolerance; the opposite counts as an *improvement*. ``passed`` is True when
    no regressions are found.
    """
    tol = {**DEFAULT_TOLERANCES, **(tolerances or {})}
    from benchmark.models import BenchmarkMetrics

    fields = metrics or BenchmarkMetrics.numeric_fields()
    base_by_mode = {a.mode: a for a in baseline.aggregates}
    report = RegressionReport(
        baseline_id=baseline.benchmark_id,
        current_id=current.benchmark_id,
    )
    # Track (mode, metric) already flagged at the mean level so the per-task pass
    # only surfaces regressions the *mean hid* (offsetting task-level moves).
    flagged: set[tuple[str, str]] = set()
    for agg in current.aggregates:
        base = base_by_mode.get(agg.mode)
        if base is None:
            continue
        report.checked_modes.append(agg.mode)
        for metric in fields:
            cur_v = agg.means.get(metric)
            base_v = base.means.get(metric)
            if cur_v is None or base_v is None:
                continue  # unmeasured on one side — not comparable
            finding = _finding(agg.mode, metric, base_v, cur_v, tol)
            if finding is None:
                continue
            flagged.add((agg.mode, metric))
            (report.regressed if finding.direction == "regressed"
             else report.improved).append(finding)

    # ── per-task pass: catch regressions the mean averages away ────────────────
    cur_by = {(r.mode, r.task_id): r.metrics for r in current.results}
    base_by = {(r.mode, r.task_id): r.metrics for r in baseline.results}
    for (mode, task_id), cur_m in cur_by.items():
        base_m = base_by.get((mode, task_id))
        if base_m is None:
            continue
        for metric in fields:
            if (mode, metric) in flagged:
                continue  # already reported at the mode level
            cur_v = getattr(cur_m, metric, None)
            base_v = getattr(base_m, metric, None)
            if cur_v is None or base_v is None:
                continue
            finding = _finding(mode, metric, float(base_v), float(cur_v), tol, task_id)
            if finding is None or finding.direction != "regressed":
                continue  # only surface hidden *regressions* here, not improvements
            report.regressed.append(finding)

    report.passed = not report.regressed
    return report


def _finding(
    mode: str, metric: str, base_v: float, cur_v: float,
    tol: dict[str, float], task_id: str = "",
) -> RegressionFinding | None:
    """Build a finding if the move exceeds tolerance in either direction, else None."""
    delta = round(cur_v - base_v, 6)
    threshold = _tolerance_for(metric, tol)
    if abs(delta) <= threshold:
        return None
    lower_better = metric in LOWER_IS_BETTER
    regressed = (delta > 0) if lower_better else (delta < 0)
    return RegressionFinding(
        mode=mode,
        metric=metric,
        baseline_value=round(base_v, 4),
        current_value=round(cur_v, 4),
        delta=delta,
        direction="regressed" if regressed else "improved",
        tolerance=threshold,
        task_id=task_id,
    )


# ── trend building ──────────────────────────────────────────────────────────────


def build_trends(
    reports: list[BenchmarkReport],
    *,
    modes: list[str] | None = None,
    metrics: list[str] | None = None,
) -> list[TrendSeries]:
    """Build one :class:`TrendSeries` per (mode, metric) across *reports*."""
    from benchmark.report import HEADLINE

    ordered = sorted(reports, key=lambda r: r.created_at)
    wanted_metrics = metrics or HEADLINE
    all_modes = modes or sorted({m for r in ordered for m in r.modes})

    series: list[TrendSeries] = []
    for mode in all_modes:
        for metric in wanted_metrics:
            points: list[TrendPoint] = []
            for rep in ordered:
                agg = rep.aggregate_for(mode)
                if agg is None:
                    continue
                value = agg.means.get(metric)
                if value is None:  # unmeasured in that run — no trend point
                    continue
                points.append(TrendPoint(
                    benchmark_id=rep.benchmark_id,
                    created_at=rep.created_at,
                    value=value,
                ))
            if points:
                series.append(TrendSeries(mode=mode, metric=metric, points=points))
    return series

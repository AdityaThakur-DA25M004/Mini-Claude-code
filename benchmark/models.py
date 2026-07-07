"""Benchmark domain models.

All models are pydantic so they round-trip cleanly to/from JSON (matching the
rest of the project) and can be aggregated, diffed, and exported to CSV.

The metric taxonomy mirrors the framework spec, in four groups:

* **Execution** — did the run do the job, and how much looping did it take.
* **Efficiency** — time, tokens, tool activity, retrieval, coverage.
* **Reasoning** — confidence calibration, evidence, planner/review quality.
* **Repository** — how much of the codebase was explored and how efficiently.

Every field is derived deterministically from Historian telemetry (see
``benchmark.metrics``); metrics whose signal a given mode never emits degrade to
``0.0`` rather than failing, so the same schema describes every mode.
"""

from __future__ import annotations

import time
from typing import Any

from pydantic import BaseModel, Field

SCHEMA_VERSION = 1


class BenchmarkMetrics(BaseModel):
    """All metrics captured for a single (task, mode) run."""

    # ── Execution ────────────────────────────────────────────────────────────
    task_success: bool = False          # run completed and produced an answer
    # None = not applicable (mode emitted no planner snapshots to measure from).
    task_completion: float | None = None  # fraction of planned tasks resolved (0..1)
    # None = no test/patch signal existed, so correctness is unmeasured (not 0).
    correctness: float | None = None    # test-pass signal (0..1)
    iterations: int = 0                 # reasoning-loop iterations
    planner_revisions: int = 0          # replans triggered (review/verify/recovery)
    review_iterations: int = 0          # review / verification passes

    # ── Efficiency ───────────────────────────────────────────────────────────
    latency_ms: float = 0.0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    estimated_cost: float = 0.0
    tool_calls: int = 0
    duplicate_tool_calls: int = 0
    retrieval_count: int = 0
    repository_coverage: float = 0.0    # explored / known files (0..1)

    # ── Reasoning ────────────────────────────────────────────────────────────
    final_confidence: float = 0.0
    # None when correctness is unmeasured or there were no reasoning snapshots —
    # calibration against an unknown truth is meaningless (was silently 0.0).
    confidence_calibration: float | None = None  # 1 - |confidence - correctness| (0..1)
    evidence_quality: float = 0.0        # collected / (collected + missing) (0..1)
    # Evidence gathered per plan, discounted by replans; distinct from
    # task_completion. None when the mode emitted no reasoning snapshots.
    planner_quality: float | None = None
    review_findings: int = 0             # total findings across review/verify
    verification_failures: int = 0       # failed stages + return-to-editing

    # ── Repository ───────────────────────────────────────────────────────────
    explored_files: int = 0
    explored_symbols: int = 0
    reused_evidence: int = 0             # re-reads of already-seen files (evidence reuse)
    search_efficiency: float = 0.0       # distinct / total searches (0..1)

    schema_version: int = SCHEMA_VERSION

    # ── flat views for reporting/CSV ─────────────────────────────────────────

    def to_dict(self) -> dict[str, Any]:
        return self.model_dump()

    @staticmethod
    def numeric_fields() -> list[str]:
        """Metric field names that are meaningfully averaged/compared."""
        return [
            "task_success", "task_completion", "correctness", "iterations",
            "planner_revisions", "review_iterations", "latency_ms",
            "prompt_tokens", "completion_tokens", "total_tokens", "estimated_cost",
            "tool_calls", "duplicate_tool_calls", "retrieval_count",
            "repository_coverage", "final_confidence", "confidence_calibration",
            "evidence_quality", "planner_quality", "review_findings",
            "verification_failures", "explored_files", "explored_symbols",
            "reused_evidence", "search_efficiency",
        ]


class ModeRunResult(BaseModel):
    """Outcome of running one task under one mode."""

    task_id: str
    task_category: str = ""
    mode: str
    run_id: str
    success: bool = False
    error: str = ""
    enabled_flags: list[str] = Field(default_factory=list)
    metrics: BenchmarkMetrics = Field(default_factory=BenchmarkMetrics)
    created_at: float = Field(default_factory=time.time)
    schema_version: int = SCHEMA_VERSION


class ModeAggregate(BaseModel):
    """Mean metrics for one mode across every task in a suite."""

    mode: str
    runs: int = 0
    success_rate: float = 0.0
    # A metric's mean is None when no run in the mode produced a value for it
    # (e.g. correctness with no test signal) — never a misleading 0.0.
    means: dict[str, float | None] = Field(default_factory=dict)
    # deltas vs the baseline mode (mean_mode - mean_baseline); empty for baseline.
    # Only metrics measurable in *both* modes appear (None on either side → skip).
    deltas_vs_baseline: dict[str, float] = Field(default_factory=dict)
    schema_version: int = SCHEMA_VERSION


class TaskComparison(BaseModel):
    """All mode results for a single task, side by side."""

    task_id: str
    task_category: str = ""
    results: list[ModeRunResult] = Field(default_factory=list)


class BenchmarkReport(BaseModel):
    """Complete result of a benchmark run over a suite × set of modes."""

    benchmark_id: str
    suite: str = ""
    created_at: float = Field(default_factory=time.time)
    modes: list[str] = Field(default_factory=list)
    task_ids: list[str] = Field(default_factory=list)
    baseline_mode: str = "baseline"
    results: list[ModeRunResult] = Field(default_factory=list)
    comparisons: list[TaskComparison] = Field(default_factory=list)
    aggregates: list[ModeAggregate] = Field(default_factory=list)
    schema_version: int = SCHEMA_VERSION

    def aggregate_for(self, mode: str) -> ModeAggregate | None:
        return next((a for a in self.aggregates if a.mode == mode), None)


# ── Regression testing ──────────────────────────────────────────────────────────


class RegressionFinding(BaseModel):
    """One metric that moved beyond the tolerance versus a baseline benchmark."""

    mode: str
    metric: str
    baseline_value: float
    current_value: float
    delta: float
    direction: str  # "regressed" | "improved"
    tolerance: float
    task_id: str = ""  # "" = mode-level (mean) finding; else a per-task finding


class RegressionReport(BaseModel):
    """Result of comparing a benchmark run to a stored baseline."""

    baseline_id: str = ""
    current_id: str = ""
    regressed: list[RegressionFinding] = Field(default_factory=list)
    improved: list[RegressionFinding] = Field(default_factory=list)
    checked_modes: list[str] = Field(default_factory=list)
    passed: bool = True
    schema_version: int = SCHEMA_VERSION


# ── Historical trend ─────────────────────────────────────────────────────────────


class TrendPoint(BaseModel):
    benchmark_id: str
    created_at: float
    value: float


class TrendSeries(BaseModel):
    """One metric tracked for one mode across historical benchmark runs."""

    mode: str
    metric: str
    points: list[TrendPoint] = Field(default_factory=list)

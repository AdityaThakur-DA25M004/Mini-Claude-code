"""Evaluation wrappers over BOTH eval systems.

* HumanEval (``evals/``) — pass@1 benchmark with a Markdown/chart report.
* Agent-task suite (``evaluation/``) — the production-pipeline task runner whose
  aggregate baseline lands in ``runs/aggregate.json``.

Agent-task runs invoke the real model and cost money, so the page gates them
behind an explicit confirm and a budget cap; everything here that *reads*
persisted results is offline-safe.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ui.bootstrap import PROJECT_ROOT, RUNS_DIR

# ── HumanEval (evals/) ──────────────────────────────────────────────────────

_HE_DIR = PROJECT_ROOT / "evals" / "results"
HUMANEVAL_MD = _HE_DIR / "report.md"
HUMANEVAL_CHART = _HE_DIR / "report_chart.png"
HUMANEVAL_LATEST = _HE_DIR / "latest.json"


def run_humaneval(num_problems: int) -> None:
    """Run the HumanEval benchmark and (re)generate its report."""
    import asyncio

    from evals.humaneval_runner import run_eval
    from evals.report import generate

    asyncio.run(run_eval(num_problems=num_problems))
    if HUMANEVAL_LATEST.exists():
        generate(HUMANEVAL_LATEST)


# ── Agent-task suite (evaluation/) ──────────────────────────────────────────

AGGREGATE_PATH = RUNS_DIR / "aggregate.json"
SUMMARY_PATH = RUNS_DIR / "summary.json"


def load_summary() -> dict[str, Any] | None:
    """Read ``runs/summary.json`` (holds the averaged 5-stage PipelineScores)."""
    if not SUMMARY_PATH.exists():
        return None
    try:
        return json.loads(SUMMARY_PATH.read_text(encoding="utf-8"))
    except Exception:
        return None


def list_tasks() -> list[Any]:
    """Every agent-task, sorted by id."""
    from evaluation.task_loader import load_all_tasks

    return load_all_tasks()


def tasks_by_category() -> dict[str, list[Any]]:
    """Agent-tasks grouped by their ``category`` field."""
    grouped: dict[str, list[Any]] = {}
    for task in list_tasks():
        grouped.setdefault(task.category, []).append(task)
    return dict(sorted(grouped.items()))


def run_agent_tasks(task_ids: list[str], *, budget: float, repeat: int = 1) -> dict[str, Any]:
    """Run the selected agent-tasks through the real pipeline, capped by *budget*.

    Writes per-run artifacts + ``runs/aggregate.json`` and returns the aggregate.
    THIS SPENDS REAL API BUDGET — callers must confirm first.
    """
    from evaluation.pricing import PricingCalculator
    from evaluation.report import write_aggregate
    from evaluation.runner import EvalRunner
    from evaluation.task_loader import load_task

    pricing = PricingCalculator(max_budget=budget)
    runner = EvalRunner(pricing=pricing)

    records: list[dict[str, Any]] = []
    for tid in task_ids:
        if not pricing.can_run():
            break
        task = load_task(tid)
        result = runner.run(task, trace=True, report=True, repeat=repeat)
        records.append(
            {
                "category": task.category,
                "task_id": task.id,
                "success": result.success,
                "overall_score": result.scores.overall_score if result.scores else 0.0,
            }
        )

    agg = write_aggregate(records, AGGREGATE_PATH) if records else {}
    return {
        "aggregate": agg,
        "records": records,
        "remaining_budget": pricing.remaining_budget(),
        "max_budget": pricing.max_budget,
    }


def load_aggregate() -> dict[str, Any] | None:
    """Read the persisted ``runs/aggregate.json`` baseline, if present."""
    if not AGGREGATE_PATH.exists():
        return None
    try:
        return json.loads(AGGREGATE_PATH.read_text(encoding="utf-8"))
    except Exception:
        return None


def list_run_dirs(limit: int = 50) -> list[Path]:
    """Most-recent-first run directories that contain a report (offline browse)."""
    if not RUNS_DIR.exists():
        return []
    dirs = [
        p for p in RUNS_DIR.iterdir()
        if p.is_dir() and (p / "metrics.json").exists()
    ]
    dirs.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return dirs[:limit]


def load_run_metrics(run_dir: Path) -> dict[str, Any] | None:
    """Load a single run's ``metrics.json`` (offline)."""
    metrics_file = run_dir / "metrics.json"
    if not metrics_file.exists():
        return None
    try:
        return json.loads(metrics_file.read_text(encoding="utf-8"))
    except Exception:
        return None

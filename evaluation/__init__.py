"""MVP Agent Evaluation Framework (Architecture V2.1 — Evaluation Layer).

Observes the production pipeline without modifying it.  All feature flags
remain as configured; the framework subscribes to the EventBus, times stages,
and reports results.

Public API::

    from evaluation.runner import EvalRunner
    from evaluation.task_loader import load_task
    from evaluation.models import EvalTask, EvalResult, EvalMetrics

CLI::

    python -m evaluation.runner --task rename_auth_service --trace --report
    python -m evaluation.runner --list
"""

from evaluation.models import (
    EvalMetrics,
    EvalResult,
    EvalSummary,
    EvalTask,
    PipelineScores,
    StageTrace,
)
from evaluation.metrics import MetricsCollector
from evaluation.pricing import PricingCalculator
from evaluation.report import ReportGenerator
from evaluation.runner import EvalRunner
from evaluation.task_loader import load_all_tasks, load_task, list_task_ids
from evaluation.tracer import EvalTracer

__all__ = [
    "EvalTask",
    "EvalResult",
    "EvalMetrics",
    "PipelineScores",
    "StageTrace",
    "EvalSummary",
    "EvalTracer",
    "MetricsCollector",
    "PricingCalculator",
    "ReportGenerator",
    "EvalRunner",
    "load_task",
    "load_all_tasks",
    "list_task_ids",
]

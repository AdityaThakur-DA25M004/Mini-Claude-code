"""Benchmark suites — named, reusable sets of tasks × modes.

A suite pins *what* to benchmark (which evaluation tasks) and *how* (which
modes), so a run is reproducible and regression-comparable over time. Built-in
suites cover common needs; custom suites are plain JSON under
``benchmark/suites/`` and are discovered automatically.

Suites reuse the evaluation task corpus (``evaluation.task_loader``) — no tasks
are redefined here.
"""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel, Field

from benchmark.modes import ExecutionMode, resolve_modes
from evaluation.models import EvalTask
from evaluation.task_loader import list_task_ids, load_all_tasks, load_task

SUITES_DIR: Path = Path(__file__).parent / "suites"


class BenchmarkSuite(BaseModel):
    """A named benchmark configuration.

    ``task_ids`` empty → every task in the corpus. ``categories`` (if given)
    filters the corpus by task category. ``modes`` empty/["all"] → every mode.
    """

    name: str
    description: str = ""
    task_ids: list[str] = Field(default_factory=list)
    categories: list[str] = Field(default_factory=list)
    modes: list[str] = Field(default_factory=list)
    schema_version: int = 1

    def resolve_tasks(self) -> list[EvalTask]:
        if self.task_ids:
            return [load_task(tid) for tid in self.task_ids]
        tasks = load_all_tasks()
        if self.categories:
            wanted = set(self.categories)
            tasks = [t for t in tasks if t.category in wanted]
        return tasks

    def resolve_modes(self) -> list[ExecutionMode]:
        return resolve_modes(self.modes or None)


# ── built-in suites ─────────────────────────────────────────────────────────────

_BUILTINS: dict[str, BenchmarkSuite] = {
    "smoke": BenchmarkSuite(
        name="smoke",
        description="One quick task across all modes — a fast wiring check.",
        task_ids=["fix_divide_zero"],
    ),
    "bug_fix": BenchmarkSuite(
        name="bug_fix",
        description="All bug-fix tasks across all modes.",
        categories=["bug_fix"],
    ),
    "core": BenchmarkSuite(
        name="core",
        description="A representative task per category across all modes.",
        task_ids=[
            "fix_divide_zero",
            "rename_auth_service",
        ],
    ),
    "full": BenchmarkSuite(
        name="full",
        description="Every evaluation task across every mode.",
    ),
}


def builtin_suites() -> dict[str, BenchmarkSuite]:
    return dict(_BUILTINS)


def load_suite(name: str, suites_dir: Path = SUITES_DIR) -> BenchmarkSuite:
    """Load a suite by name: a JSON file under *suites_dir* wins over built-ins."""
    path = suites_dir / f"{name}.json"
    if path.is_file():
        data = json.loads(path.read_text(encoding="utf-8"))
        return BenchmarkSuite(**data)
    if name in _BUILTINS:
        return _BUILTINS[name]
    raise FileNotFoundError(
        f"Unknown suite '{name}'. Built-ins: {', '.join(_BUILTINS)}; "
        f"or add {suites_dir / (name + '.json')}"
    )


def list_suites(suites_dir: Path = SUITES_DIR) -> list[str]:
    """All suite names — built-ins plus any JSON files under *suites_dir*."""
    names = set(_BUILTINS)
    if suites_dir.is_dir():
        names.update(p.stem for p in suites_dir.glob("*.json"))
    return sorted(names)


def ad_hoc_suite(
    task_ids: list[str] | None, categories: list[str] | None, modes: list[str] | None
) -> BenchmarkSuite:
    """Build an unnamed suite from CLI arguments."""
    if task_ids:
        missing = [t for t in task_ids if t not in set(list_task_ids())]
        if missing:
            raise FileNotFoundError(f"Unknown task id(s): {', '.join(missing)}")
    return BenchmarkSuite(
        name="ad-hoc",
        description="Ad-hoc suite from CLI arguments.",
        task_ids=task_ids or [],
        categories=categories or [],
        modes=modes or [],
    )

"""Load evaluation tasks from the tasks directory.

Each task lives in its own subdirectory as ``task.json``.  The loader
searches recursively so new categories can be added without code changes.
"""

from __future__ import annotations

import json
from pathlib import Path

from evaluation.models import EvalTask

TASKS_DIR: Path = Path(__file__).parent / "tasks"


def _resolve_repository(data: dict, task_json_path: Path) -> dict:
    """Resolve repository path to absolute, relative to the task.json directory."""
    repo_rel = data.get("repository", "./repository")
    repo_abs = (task_json_path.parent / repo_rel).resolve()
    return {**data, "repository": str(repo_abs)}


def load_task(task_id: str, tasks_dir: Path = TASKS_DIR) -> EvalTask:
    """Load a single task by ``id`` field.  Raises FileNotFoundError if missing."""
    for path in sorted(tasks_dir.rglob("task.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if data.get("id") == task_id:
            return EvalTask(**_resolve_repository(data, path))
    raise FileNotFoundError(f"Task '{task_id}' not found under {tasks_dir}")


def load_all_tasks(tasks_dir: Path = TASKS_DIR) -> list[EvalTask]:
    """Return every task found under *tasks_dir*, sorted by id."""
    tasks: list[EvalTask] = []
    for path in sorted(tasks_dir.rglob("task.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            tasks.append(EvalTask(**_resolve_repository(data, path)))
        except Exception:
            continue
    return tasks


def load_tasks_by_category(category: str, tasks_dir: Path = TASKS_DIR) -> list[EvalTask]:
    """Return all tasks whose ``category`` field matches."""
    return [t for t in load_all_tasks(tasks_dir) if t.category == category]


def list_task_ids(tasks_dir: Path = TASKS_DIR) -> list[str]:
    """Return sorted list of all task ids found under *tasks_dir*."""
    ids: list[str] = []
    for path in sorted(tasks_dir.rglob("task.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            tid = data.get("id", "")
            if tid:
                ids.append(tid)
        except Exception:
            continue
    return ids

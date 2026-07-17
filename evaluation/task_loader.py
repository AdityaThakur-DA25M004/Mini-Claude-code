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


def resolve_task_repo(task: EvalTask) -> Path | None:
    """Return the task's repository fixture directory, or ``None`` if none.

    A task with an empty ``repository`` field is intentionally *description
    only* (the agent works from the prompt with no seed files) — this returns
    ``None`` for those.

    Otherwise the task declares a fixture, and it MUST exist on disk. The
    fixtures live under ``evaluation/tasks/<category>/<id>/repository/`` and are
    committed to the repo. If the directory is missing we raise instead of
    silently degrading to a description-only prompt: running the agent against
    an empty working directory produces meaningless pass/fail data with no error
    to explain why, which is exactly the trap a fresh clone would fall into.
    """
    raw = (task.repository or "").strip()
    if not raw:
        return None
    repo_path = Path(raw)
    if repo_path.is_dir():
        return repo_path
    raise FileNotFoundError(
        f"Repository fixture missing for task '{task.id}': {repo_path}\n"
        f"Fixtures live under evaluation/tasks/<category>/<id>/repository/ and are "
        f"committed to the repo. Re-checkout or restore them (e.g. `git checkout -- "
        f"evaluation/tasks`), or set the task's \"repository\" field to \"\" for a "
        f"description-only task."
    )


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

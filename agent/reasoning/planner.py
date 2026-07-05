"""Explicit Planner component (Goal 2).

Separates planning from observation. Where the base loop's ``_revise_plan`` keeps
a flat step *log*, this maintains a live *task graph* and updates the execution
strategy: it reprioritizes, removes completed work, splits large tasks, merges
duplicates, and generates the next objective.

Observe provides *evidence* (the observation analysis + evidence graph); the
Planner turns that evidence into strategy. Deterministic and dependency-free; it
speaks the same status vocabulary as the heavyweight Planner Stack
(:mod:`agent.planning`) via :mod:`agent.reasoning.models`.
"""

from __future__ import annotations

import re
from typing import Any

from agent.reasoning.models import (
    COMPLETED,
    PENDING,
    RUNNING,
    TERMINAL_STATUSES,
    new_task,
)


def _norm(objective: str) -> str:
    return re.sub(r"\s+", " ", objective.strip().lower())


def init_graph(goal: str) -> dict[str, Any]:
    """Create a task graph seeded with the root goal."""
    root = new_task(goal or "achieve the user goal", kind="solve")
    root["status"] = RUNNING
    return {"goal": goal, "tasks": [root], "next_objective": goal}


def _find_by_objective(tasks: list[dict[str, Any]], objective: str) -> dict[str, Any] | None:
    target = _norm(objective)
    for t in tasks:
        if _norm(t["objective"]) == target:
            return t
    return None


def merge_duplicates(tasks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Collapse tasks with identical normalized objectives, keeping the furthest along."""
    order = {PENDING: 0, RUNNING: 1, COMPLETED: 2}
    merged: dict[str, dict[str, Any]] = {}
    for t in tasks:
        key = _norm(t["objective"])
        cur = merged.get(key)
        if cur is None or order.get(t["status"], 0) > order.get(cur["status"], 0):
            merged[key] = t
    return list(merged.values())


def reprioritize(tasks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Order tasks: active work first (lowest confidence first), terminal last."""
    def sort_key(t: dict[str, Any]) -> tuple[int, float]:
        terminal = 1 if t["status"] in TERMINAL_STATUSES else 0
        # Within non-terminal, chase the least-confident (most-needing) task first.
        return (terminal, t.get("confidence", 0.0))

    return sorted(tasks, key=sort_key)


def split_task(task_graph: dict[str, Any], task_id: str, sub_objectives: list[str]) -> dict[str, Any]:
    """Replace a task with dependent subtasks (task decomposition)."""
    tasks = list(task_graph.get("tasks", []))
    idx = next((i for i, t in enumerate(tasks) if t["id"] == task_id), None)
    if idx is None or not sub_objectives:
        return task_graph
    parent = tasks[idx]
    subs = [new_task(obj, kind=parent.get("kind", "explore"), depends_on=[parent["id"]]) for obj in sub_objectives]
    parent = {**parent, "status": RUNNING, "metadata_split": True}
    tasks[idx] = parent
    tasks.extend(subs)
    return {**task_graph, "tasks": tasks}


def _seed_from_recommendations(
    tasks: list[dict[str, Any]],
    recommendations: list[dict[str, Any]],
    explored: set[str],
) -> None:
    """Add tasks for the advisor's top file/edit recommendations (Requirement 3).

    Only unexplored file/edit-location targets become tasks, so the planner is
    actively steered toward high-value, not-yet-seen artifacts instead of
    re-searching what it already read.
    """
    seeded = 0
    for rec in recommendations:
        if seeded >= 3:
            break
        kind = rec.get("kind")
        if kind not in ("file", "edit_location"):
            continue
        target = rec.get("target", "")
        if not target:
            continue
        node_id = f"file:{rec.get('file_path') or target}"
        if node_id in explored:
            continue
        verb = "edit" if kind == "edit_location" else "inspect"
        objective = f"{verb} {target}"
        if _find_by_objective(tasks, objective) is not None:
            continue
        task = new_task(objective, kind="edit" if kind == "edit_location" else "read")
        task["confidence"] = float(rec.get("confidence", 0.0)) * 0.5
        tasks.append(task)
        seeded += 1


def ingest(
    task_graph: dict[str, Any] | None,
    analysis: dict[str, Any],
    *,
    goal: str,
    explored: set[str],
    confidence_overall: float,
    recommendations: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Update the task graph from one observation analysis + evidence.

    - discovers new inspection tasks from newly-focused files;
    - seeds tasks from Repository Advisor recommendations when provided
      (Repository Intelligence 2.0), avoiding already-explored files;
    - marks tasks complete when their artifact is explored and confidence is high;
    - increments attempts on tasks whose leads were invalidated;
    - merges duplicates, reprioritizes, and recomputes the next objective.

    ``recommendations`` defaults to ``None`` so existing callers are unaffected.
    """
    tg = task_graph if task_graph and task_graph.get("tasks") else init_graph(goal)
    tasks = [dict(t) for t in tg["tasks"]]

    focus = analysis.get("focus", {})
    # 1. Discover inspection tasks for newly-seen files (bounded).
    for path in focus.get("files", [])[:5]:
        objective = f"inspect {path}"
        existing = _find_by_objective(tasks, objective)
        node_id = f"file:{path}"
        if existing is None:
            t = new_task(objective, kind="read")
            if node_id in explored:
                t["status"] = COMPLETED
                t["confidence"] = 1.0
            tasks.append(t)
        elif node_id in explored and existing["status"] not in TERMINAL_STATUSES:
            existing["status"] = COMPLETED
            existing["confidence"] = max(existing.get("confidence", 0.0), 0.9)

    # 1b. Seed high-value, unexplored targets from the Repository Advisor.
    if recommendations:
        _seed_from_recommendations(tasks, recommendations, explored)

    # 2. Invalidated leads → bump attempts on active tasks (signals need to replan).
    if analysis.get("invalidated_assumptions"):
        for t in tasks:
            if t["status"] == RUNNING:
                t["attempts"] = t.get("attempts", 0) + 1

    # 3. Propagate overall confidence onto the root goal; complete it when high
    #    and every other task is terminal.
    for t in tasks:
        if t.get("kind") == "solve":
            t["confidence"] = round(confidence_overall, 4)
            others_done = all(
                o["status"] in TERMINAL_STATUSES for o in tasks if o["id"] != t["id"]
            )
            if others_done and confidence_overall >= 0.75:
                t["status"] = COMPLETED

    tasks = merge_duplicates(tasks)
    tasks = reprioritize(tasks)

    next_obj = next((t["objective"] for t in tasks if t["status"] not in TERMINAL_STATUSES), "")
    status = "complete" if not next_obj else "in_progress"
    return {"goal": goal or tg.get("goal", ""), "tasks": tasks, "next_objective": next_obj, "status": status}


def record_verification(
    task_graph: dict[str, Any] | None,
    report: dict[str, Any],
) -> dict[str, Any]:
    """Fold a Verification Pipeline result into the task graph (triggers replan).

    When the staged pipeline does not accept the turn, the planner should react
    *before* completion: bump ``attempts`` on the active work (which
    :func:`agent.reasoning.reflection.reflect_on` reads to set ``should_replan``)
    and, for a hard failure, append an explicit remediation task so the run has
    open work again. A passing/accepted report is a no-op.

    Backward compatible: returns the graph unchanged when there is no graph or the
    report accepted the turn, so non-reasoning callers are unaffected.
    """
    if not task_graph or not task_graph.get("tasks"):
        return task_graph or {}
    decision = report.get("decision", "accept")
    if decision == "accept":
        return task_graph

    tasks = [dict(t) for t in task_graph["tasks"]]
    for t in tasks:
        if t["status"] == RUNNING:
            t["attempts"] = t.get("attempts", 0) + 1

    failed_stages = [
        s.get("name", "") for s in report.get("stages", [])
        if s.get("status") == "failed"
    ]
    if decision == "return_to_editing":
        detail = ", ".join(failed_stages) or "verification"
        objective = f"fix verification failures ({detail})"
        if _find_by_objective(tasks, objective) is None:
            remediation = new_task(objective, kind="edit")
            remediation["status"] = PENDING
            tasks.append(remediation)

    tasks = reprioritize(tasks)
    next_obj = next((t["objective"] for t in tasks if t["status"] not in TERMINAL_STATUSES), "")
    return {
        **task_graph,
        "tasks": tasks,
        "next_objective": next_obj,
        "status": "in_progress" if next_obj else task_graph.get("status", "in_progress"),
    }


def open_tasks(task_graph: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Non-terminal tasks."""
    return [t for t in (task_graph or {}).get("tasks", []) if t["status"] not in TERMINAL_STATUSES]


def all_complete(task_graph: dict[str, Any] | None) -> bool:
    """True when a task graph exists and has no open tasks."""
    tasks = (task_graph or {}).get("tasks", [])
    return bool(tasks) and all(t["status"] in TERMINAL_STATUSES for t in tasks)

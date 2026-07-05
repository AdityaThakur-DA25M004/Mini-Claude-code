"""Completion verification for the Review Agent.

Beyond per-edit quality, the agent verifies that the *turn as a whole* is really
done: the requested change landed, all planned tasks are complete, edits stayed
in the planned scope, impacted tests were identified/run, and the loop's
confidence is actually justified. Reuses the reasoning-loop state (task graph,
confidence, evidence, advisor recommendations) and the repository graphs.

Returns ``(findings, summary)`` — the summary is a compact dict recorded in
telemetry and the review report.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

from agent.repository.advisor_util import is_test_file, module_of, normalize_path
from agent.review_agent.models import Finding, Severity
from config import settings

if TYPE_CHECKING:
    from agent.review_agent.context import RepoContext
    from agent.review_agent.models import EditRecord

_FILE_TOKEN = re.compile(r"[\w./\\-]+\.py\b")


def verify(
    state: dict[str, Any],
    edits: list[EditRecord],
    ctx: RepoContext | None,
) -> tuple[list[Finding], dict[str, Any]]:
    """Run all verification checks; return findings + a summary dict."""
    findings: list[Finding] = []
    summary: dict[str, Any] = {}

    findings += _verify_task_completed(edits, summary)
    findings += _verify_planned_tasks(state, summary)
    findings += _verify_edit_scope(state, edits, summary)
    findings += _verify_impacted_tests(state, edits, ctx, summary)
    findings += _verify_confidence(state, edits, summary)
    return findings, summary


def _verify_task_completed(edits: list[EditRecord], summary: dict[str, Any]) -> list[Finding]:
    rolled = [e.file_path for e in edits if e.rolled_back]
    failed = [e.file_path for e in edits if e.tests_passed is False]
    completed = not rolled and not failed
    summary["task_completed"] = completed
    if completed:
        return []
    bad = sorted(set(rolled) | set(failed))
    return [
        Finding(
            severity=Severity.Critical.value,
            category="verification",
            explanation=f"Edit(s) did not pass tests / were rolled back: {', '.join(bad)}.",
            confidence=0.9,
            affected_files=bad,
            suggested_fix="Fix the failing change so tests pass before completing.",
        )
    ]


def _verify_planned_tasks(state: dict[str, Any], summary: dict[str, Any]) -> list[Finding]:
    task_graph = state.get("task_graph") or {}
    if not task_graph.get("tasks"):
        return []
    from agent.reasoning import planner

    open_tasks = planner.open_tasks(task_graph)
    summary["planned_tasks_open"] = len(open_tasks)
    if not open_tasks:
        return []
    objectives = [t.get("objective", "") for t in open_tasks[:5]]
    return [
        Finding(
            severity=Severity.Major.value,
            category="verification",
            explanation=f"{len(open_tasks)} planned task(s) still open: {'; '.join(objectives)}.",
            confidence=0.6,
            affected_files=[],
            suggested_fix="Complete the remaining planned tasks or mark them out of scope.",
        )
    ]


def _planned_targets(state: dict[str, Any]) -> set[str]:
    """File basenames the planner/advisor intended to touch."""
    targets: set[str] = set()
    for t in (state.get("task_graph") or {}).get("tasks", []):
        for tok in _FILE_TOKEN.findall(t.get("objective", "")):
            targets.add(normalize_path(tok).rsplit("/", 1)[-1])
    for rec in state.get("repo_recommendations") or []:
        if rec.get("kind") in ("file", "edit_location"):
            fp = rec.get("file_path") or rec.get("target", "")
            if fp:
                targets.add(normalize_path(fp).rsplit("/", 1)[-1])
    return targets


def _verify_edit_scope(
    state: dict[str, Any], edits: list[EditRecord], summary: dict[str, Any]
) -> list[Finding]:
    planned = _planned_targets(state)
    if not planned:
        return []
    out_of_scope = [
        e.file_path for e in edits
        if not e.is_test and normalize_path(e.file_path).rsplit("/", 1)[-1] not in planned
    ]
    summary["out_of_scope"] = out_of_scope
    if not out_of_scope:
        return []
    return [
        Finding(
            severity=Severity.Minor.value,
            category="verification",
            explanation=f"Edited file(s) outside the planned scope: {', '.join(out_of_scope[:6])}.",
            confidence=0.5,
            affected_files=out_of_scope,
            suggested_fix="Confirm these edits are intended; update the plan if so.",
        )
    ]


def _verify_impacted_tests(
    state: dict[str, Any],
    edits: list[EditRecord],
    ctx: RepoContext | None,
    summary: dict[str, Any],
) -> list[Finding]:
    tests_run = any(e.tests_passed is not None for e in edits) or _ran_tests(state)
    impacted: set[str] = set()
    if ctx is not None:
        for e in edits:
            if e.is_test:
                continue
            mod = module_of(_match_module_path(ctx, e.file_path), ctx.snapshot) if ctx else ""
            if not mod:
                continue
            for dep in ctx.dependency_graph.dependents_of(mod):
                if is_test_file(dep) or "test" in dep.split(".")[-1]:
                    impacted.add(dep)
    summary["impacted_tests"] = sorted(impacted)
    summary["tests_run"] = tests_run
    if impacted and not tests_run:
        return [
            Finding(
                severity=Severity.Major.value,
                category="verification",
                explanation=f"Impacted tests were not run: {', '.join(sorted(impacted)[:6])}.",
                confidence=0.6,
                affected_files=[e.file_path for e in edits if not e.is_test],
                suggested_fix="Run the impacted tests before completing.",
            )
        ]
    return []


def _match_module_path(ctx: RepoContext, file_path: str) -> str:
    norm = normalize_path(file_path)
    base = norm.rsplit("/", 1)[-1]
    for rf in ctx.snapshot.files:
        rfn = normalize_path(rf.file_path)
        if rfn.endswith(norm) or norm.endswith(rfn) or rfn.rsplit("/", 1)[-1] == base:
            return rf.file_path
    return ""


def _ran_tests(state: dict[str, Any]) -> bool:
    for obs in state.get("observations", []) or []:
        if str(obs.get("tool", "")) in ("run_tests", "write_and_test") and obs.get("ok", True):
            return True
    return False


def _verify_confidence(
    state: dict[str, Any], edits: list[EditRecord], summary: dict[str, Any]
) -> list[Finding]:
    conf = float((state.get("confidence") or {}).get("overall", 0.0))
    threshold = float(getattr(settings, "reasoning_confidence_threshold", 0.75))
    if conf < threshold:
        summary["confidence_justified"] = True  # not high enough to over-claim
        return []
    evidence_missing = bool((state.get("evidence") or {}).get("missing"))
    unresolved = (
        evidence_missing
        or any(e.rolled_back for e in edits)
        or summary.get("planned_tasks_open", 0) > 0
        or (summary.get("impacted_tests") and not summary.get("tests_run"))
    )
    summary["confidence_justified"] = not unresolved
    if not unresolved:
        return []
    return [
        Finding(
            severity=Severity.Major.value,
            category="verification",
            explanation=(
                f"Confidence {conf:.2f} ≥ threshold {threshold:.2f} but evidence is incomplete "
                "(missing evidence, open tasks, or unrun impacted tests)."
            ),
            confidence=0.6,
            affected_files=[],
            suggested_fix="Gather the missing evidence or lower confidence before finishing.",
        )
    ]

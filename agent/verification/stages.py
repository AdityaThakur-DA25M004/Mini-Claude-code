"""The seven verification stages.

Each stage is a small, deterministic function that inspects the turn's generated
edits (and, where available, the repository context) and returns a
:class:`~agent.verification.models.StageResult` carrying a *status*, a
*confidence*, and a list of *findings*. Every stage **reuses existing
infrastructure** — the Review Agent's deterministic ``checks``, its completion
``verification`` helpers, the repository graphs, and ``ImpactAnalyzer`` — rather
than re-implementing analysis.

Stage order (each builds on the last):

1. Static Analysis      — syntax, style, maintainability, unnecessary edits.
2. Repository Consistency — duplicated logic across the repo.
3. Dependency Validation  — internal imports resolve; no obvious import cycle.
4. Targeted Test Discovery — impacted tests found; public code has coverage.
5. Test Execution        — edits landed (not rolled back) and impacted tests ran.
6. Regression Prediction  — blast radius of edited public symbols.
7. Review Agent          — holistic completion verification + optional LLM.

The shared ``summary`` dict is threaded through the stages exactly like the
original :func:`agent.review_agent.verification.verify` summary, so
completion-confidence reasoning (stage 7) still sees ``planned_tasks_open`` etc.
"""

from __future__ import annotations

import ast
from time import perf_counter
from typing import TYPE_CHECKING, Any

from agent.review_agent import checks, verification
from agent.review_agent.models import Finding, Severity
from agent.verification.models import StageResult
from utils.logger import get_logger

if TYPE_CHECKING:
    from agent.review_agent.context import RepoContext
    from agent.review_agent.models import EditRecord

logger = get_logger(__name__)


def _timed(name: str, ran: bool, findings: list[Finding], summary: dict[str, Any], t0: float) -> StageResult:
    return StageResult.build(
        name, findings, ran=ran, summary=summary,
        duration_ms=round((perf_counter() - t0) * 1000, 3),
    )


# ── Stage 1: Static Analysis ─────────────────────────────────────────────────

def static_analysis(edits: list[EditRecord], ctx: RepoContext | None, state: dict) -> StageResult:
    """Text-only correctness/style: syntax, style, maintainability, empties."""
    t0 = perf_counter()
    findings: list[Finding] = []
    for e in edits:
        syntax = checks.check_syntax(e)
        if syntax:
            findings += syntax
            continue  # unparseable — the rest of static analysis can't apply
        findings += checks.check_unnecessary(e, ctx)
        findings += checks.check_style(e)
        findings += checks.check_maintainability(e)
    return _timed("static_analysis", True, findings, {"edits": len(edits)}, t0)


# ── Stage 2: Repository Consistency ──────────────────────────────────────────

def repository_consistency(edits: list[EditRecord], ctx: RepoContext | None, state: dict) -> StageResult:
    """Duplicated logic: a public function name already defined elsewhere."""
    t0 = perf_counter()
    if ctx is None:
        return StageResult.skipped("repository_consistency", "no repository snapshot")
    findings: list[Finding] = []
    for e in edits:
        findings += checks.check_duplication(e, ctx)
    return _timed("repository_consistency", True, findings, {}, t0)


# ── Stage 3: Dependency Validation ───────────────────────────────────────────

def dependency_validation(edits: list[EditRecord], ctx: RepoContext | None, state: dict) -> StageResult:
    """Internal imports resolve to real modules; flag obvious import cycles."""
    t0 = perf_counter()
    if ctx is None:
        return StageResult.skipped("dependency_validation", "no repository snapshot")
    findings: list[Finding] = []
    for e in edits:
        findings += checks.check_architecture(e, ctx)   # unresolved internal imports
        findings += _cycle_findings(e, ctx)
    return _timed("dependency_validation", True, findings, {}, t0)


def _cycle_findings(edit: EditRecord, ctx: RepoContext) -> list[Finding]:
    """Flag a new import from module M to N where N already depends on M (cycle)."""
    try:
        rf = checks._snapshot_file(ctx, edit.file_path)
        module = getattr(rf, "module_name", "") if rf else ""
        if not module:
            return []  # brand-new file — no existing dependency edges to cycle with
        tree = ast.parse(edit.content)
        modules = ctx.module_names()
        cycles: list[str] = []
        for node in ast.walk(tree):
            target = ""
            if isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                target = node.module
            elif isinstance(node, ast.Import) and node.names:
                target = node.names[0].name
            if not target or target == module or target not in modules:
                continue
            if module in ctx.dependency_graph.dependencies_of(target):
                cycles.append(target)
        if not cycles:
            return []
        return [
            Finding(
                severity=Severity.Major.value,
                category="dependency",
                explanation=(
                    f"Importing {', '.join(sorted(set(cycles))[:4])} from '{module}' "
                    "introduces a circular dependency."
                ),
                confidence=0.5,
                affected_files=[edit.file_path],
                suggested_fix="Invert the dependency or move the shared symbol to a lower-level module.",
                metadata={"cycles": sorted(set(cycles))[:8]},
            )
        ]
    except Exception:  # pragma: no cover - defensive
        return []


# ── Stage 4: Targeted Test Discovery ─────────────────────────────────────────

def test_discovery(edits: list[EditRecord], ctx: RepoContext | None, state: dict) -> StageResult:
    """Discover impacted tests and flag public edits with no coverage."""
    t0 = perf_counter()
    if ctx is None:
        return StageResult.skipped("test_discovery", "no repository snapshot")
    findings: list[Finding] = []
    for e in edits:
        findings += checks.check_missing_tests(e, ctx)   # uncovered public callables
    # Reuse the completion verifier's impacted-test discovery (writes into summary).
    impacted: dict[str, Any] = {}
    verification._verify_impacted_tests(state, edits, ctx, impacted)
    discovered = impacted.get("impacted_tests", [])
    summary = {"impacted_tests": discovered}
    if discovered:
        findings.append(
            Finding(
                severity=Severity.Informational.value,
                category="tests",
                explanation=f"Impacted tests to run: {', '.join(discovered[:8])}.",
                confidence=0.8,
                affected_files=[e.file_path for e in edits if not e.is_test],
                suggested_fix="Ensure these tests are executed for the change.",
                metadata={"impacted_tests": discovered[:20]},
            )
        )
    return _timed("test_discovery", True, findings, summary, t0)


# ── Stage 5: Test Execution ──────────────────────────────────────────────────

def test_execution(edits: list[EditRecord], ctx: RepoContext | None, state: dict) -> StageResult:
    """Edits landed (not rolled back / not failing) and impacted tests were run."""
    t0 = perf_counter()
    summary: dict[str, Any] = {}
    findings: list[Finding] = []
    findings += verification._verify_task_completed(edits, summary)
    findings += verification._verify_impacted_tests(state, edits, ctx, summary)
    return _timed("test_execution", True, findings, summary, t0)


# ── Stage 6: Regression Prediction ───────────────────────────────────────────

def regression_prediction(edits: list[EditRecord], ctx: RepoContext | None, state: dict) -> StageResult:
    """Blast radius of edited public symbols via ImpactAnalyzer."""
    t0 = perf_counter()
    if ctx is None:
        return StageResult.skipped("regression_prediction", "no repository snapshot")
    findings: list[Finding] = []
    for e in edits:
        findings += checks.check_regression(e, ctx)
    return _timed("regression_prediction", True, findings, {}, t0)


# ── Stage 7: Review Agent ────────────────────────────────────────────────────

def review_agent_stage(
    edits: list[EditRecord],
    ctx: RepoContext | None,
    state: dict,
    prior_findings: list[Finding],
    shared_summary: dict[str, Any],
) -> StageResult:
    """Holistic completion verification + optional LLM escalation.

    Stages 1-6 covered per-edit quality; stage 7 is the Review Agent's judgment
    role: it verifies the *turn* is done (planned tasks, edit scope, confidence
    justified) and, only when the deterministic stages were inconclusive and the
    sub-flag is set, consults the LLM. ``shared_summary`` carries the earlier
    stages' summary (impacted_tests / tests_run / …) so the confidence check sees
    the full picture, mirroring the original single-pass verifier.
    """
    t0 = perf_counter()
    from agent.review_agent.agent import ReviewAgent

    summary = dict(shared_summary)
    findings: list[Finding] = []
    findings += verification._verify_planned_tasks(state, summary)
    findings += verification._verify_edit_scope(state, edits, summary)
    findings += verification._verify_confidence(state, edits, summary)

    used_llm = False
    agent = ReviewAgent()
    combined = [*prior_findings, *findings]
    from config import settings

    if agent._should_escalate(combined, edits) and getattr(
        settings, "enable_review_agent_llm", False
    ):
        findings += agent._llm_review(edits)
        used_llm = True

    summary["used_llm"] = used_llm
    result = _timed("review_agent", True, findings, summary, t0)
    return result

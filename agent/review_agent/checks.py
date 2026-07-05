"""Deterministic review checks (no LLM).

Each function inspects one :class:`~agent.review_agent.models.EditRecord` and
returns zero or more :class:`~agent.review_agent.models.Finding`. Everything here
is decidable from the source text plus the repository graphs — the LLM is only
consulted (elsewhere) when these cannot decide.
"""

from __future__ import annotations

import ast
from typing import TYPE_CHECKING

from agent.repository.advisor_util import normalize_path
from agent.review_agent.models import Finding, Severity

if TYPE_CHECKING:
    from agent.repository.models import RepositoryFile
    from agent.review_agent.context import RepoContext

_MAX_LINE = 120


def _parse(content: str) -> ast.Module | None:
    try:
        return ast.parse(content)
    except SyntaxError:
        return None


def _snapshot_file(ctx: RepoContext, file_path: str) -> RepositoryFile | None:
    """Match an edited path to a snapshot file by suffix/basename."""
    norm = normalize_path(file_path)
    base = norm.rsplit("/", 1)[-1]
    for rf in ctx.snapshot.files:
        rfn = normalize_path(rf.file_path)
        if rfn.endswith(norm) or norm.endswith(rfn) or rfn.rsplit("/", 1)[-1] == base:
            return rf
    return None


def _public_defs(tree: ast.Module) -> list[ast.AST]:
    return [
        n for n in tree.body
        if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef)
        and not n.name.startswith("_")
    ]


# ── correctness ────────────────────────────────────────────────────────────────

def check_syntax(edit) -> list[Finding]:
    """A syntax error is an unambiguous critical defect."""
    try:
        ast.parse(edit.content)
    except SyntaxError as exc:
        return [
            Finding(
                severity=Severity.Critical.value,
                category="correctness",
                explanation=f"Edited {edit.file_path} does not parse: {exc.msg} (line {exc.lineno}).",
                confidence=1.0,
                affected_files=[edit.file_path],
                suggested_fix=f"Fix the syntax error at line {exc.lineno}.",
                metadata={"lineno": exc.lineno},
            )
        ]
    return []


# ── regression risk ─────────────────────────────────────────────────────────────

def check_regression(edit, ctx: RepoContext | None) -> list[Finding]:
    """Modifying a widely-called symbol is a regression risk (via ImpactAnalyzer)."""
    if ctx is None or edit.is_test:
        return []
    rf = _snapshot_file(ctx, edit.file_path)
    if rf is None:
        return []  # brand-new file — nothing depends on it yet
    worst = None
    for sym in rf.symbols:
        if not sym.is_public:
            continue
        report = ctx.impact.analyze(sym, ctx.snapshot, ctx.import_graph, ctx.call_graph)
        if worst is None or report.estimated_risk > worst.estimated_risk:
            worst = report
    if worst is None:
        return []
    if worst.estimated_risk >= 0.5 or len(worst.direct_callers) >= 3:
        return [
            Finding(
                severity=Severity.Major.value,
                category="regression",
                explanation=(
                    f"Editing '{worst.symbol_name}' has regression risk "
                    f"{worst.estimated_risk:.2f}: {len(worst.direct_callers)} direct caller(s), "
                    f"{len(worst.affected_files)} affected file(s)."
                ),
                confidence=0.6,
                affected_files=[edit.file_path, *worst.affected_files][:8],
                suggested_fix="Re-run the impacted callers' tests and confirm the contract is preserved.",
                metadata={"risk": worst.estimated_risk, "direct_callers": len(worst.direct_callers)},
            )
        ]
    return []


# ── missing tests ────────────────────────────────────────────────────────────────

def check_missing_tests(edit, ctx: RepoContext | None) -> list[Finding]:
    """Public callables edited in non-test files should be covered by a test."""
    if ctx is None or edit.is_test:
        return []
    tree = _parse(edit.content)
    if tree is None:
        return []
    public = [n for n in _public_defs(tree) if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef)]
    if not public:
        return []

    repo_has_tests = any(
        normalize_path(rf.file_path).rsplit("/", 1)[-1].startswith("test_")
        for rf in ctx.snapshot.files
    )
    uncovered = [
        n.name for n in public
        if not _has_test_reference(ctx, n.name)
    ]
    if not uncovered:
        return []
    severity = Severity.Major if repo_has_tests else Severity.Minor
    return [
        Finding(
            severity=severity.value,
            category="tests",
            explanation=f"No test references found for: {', '.join(uncovered[:6])}.",
            confidence=0.5,
            affected_files=[edit.file_path],
            suggested_fix="Add unit tests covering the new/changed public functions.",
            metadata={"uncovered": uncovered[:12]},
        )
    ]


def _has_test_reference(ctx: RepoContext, name: str) -> bool:
    for ref in ctx.symbol_index.find_references(name):
        if normalize_path(ref.file_path).rsplit("/", 1)[-1].startswith("test_"):
            return True
    # Also scan test files' imported names directly.
    for rf in ctx.snapshot.files:
        if not normalize_path(rf.file_path).rsplit("/", 1)[-1].startswith("test_"):
            continue
        for imp in rf.imports:
            if name in imp.names:
                return True
    return False


# ── duplicated logic ─────────────────────────────────────────────────────────────

def check_duplication(edit, ctx: RepoContext | None) -> list[Finding]:
    """A function whose name already exists elsewhere may be duplicated logic."""
    if ctx is None:
        return []
    tree = _parse(edit.content)
    if tree is None:
        return []
    dupes: list[str] = []
    for n in tree.body:
        if not isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef) or n.name.startswith("_"):
            continue
        existing = ctx.symbol_index.find_symbol(n.name)
        if any(not _same_file(s.file_path, edit.file_path) for s in existing):
            dupes.append(n.name)
    if not dupes:
        return []
    return [
        Finding(
            severity=Severity.Minor.value,
            category="duplication",
            explanation=f"Function name(s) already defined elsewhere: {', '.join(dupes[:6])}.",
            confidence=0.4,
            affected_files=[edit.file_path],
            suggested_fix="Confirm this is not re-implementing existing logic; reuse if so.",
            metadata={"duplicates": dupes[:12]},
        )
    ]


def _same_file(a: str, b: str) -> bool:
    return normalize_path(a).rsplit("/", 1)[-1] == normalize_path(b).rsplit("/", 1)[-1]


# ── unnecessary edits ────────────────────────────────────────────────────────────

def check_unnecessary(edit, ctx: RepoContext | None) -> list[Finding]:
    """An empty/whitespace-only edit is almost certainly unnecessary."""
    if edit.content.strip():
        return []
    return [
        Finding(
            severity=Severity.Minor.value,
            category="unnecessary",
            explanation=f"Edit to {edit.file_path} has no meaningful content.",
            confidence=0.7,
            affected_files=[edit.file_path],
            suggested_fix="Drop this edit or supply real content.",
        )
    ]


# ── architectural consistency ────────────────────────────────────────────────────

def check_architecture(edit, ctx: RepoContext | None) -> list[Finding]:
    """Flag imports of internal modules that do not exist in the repository."""
    if ctx is None:
        return []
    tree = _parse(edit.content)
    if tree is None:
        return []
    modules = ctx.module_names()
    top_packages = {m.split(".")[0] for m in modules}
    unresolved: list[str] = []
    for node in ast.walk(tree):
        target = ""
        if isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            target = node.module
        elif isinstance(node, ast.Import):
            target = node.names[0].name if node.names else ""
        if not target or target.split(".")[0] not in top_packages:
            continue
        if target not in modules and not any(m.startswith(target + ".") for m in modules):
            unresolved.append(target)
    if not unresolved:
        return []
    return [
        Finding(
            severity=Severity.Major.value,
            category="architecture",
            explanation=f"Imports internal module(s) not found in the repo: {', '.join(sorted(set(unresolved))[:6])}.",
            confidence=0.6,
            affected_files=[edit.file_path],
            suggested_fix="Correct the import path or add the missing module.",
            metadata={"unresolved": sorted(set(unresolved))[:12]},
        )
    ]


# ── style + maintainability ──────────────────────────────────────────────────────

def check_style(edit) -> list[Finding]:
    if not edit.content.strip():
        return []
    lines = edit.content.splitlines()
    tabs = sum(1 for ln in lines if ln.startswith("\t"))
    trailing = sum(1 for ln in lines if ln != ln.rstrip())
    long_lines = sum(1 for ln in lines if len(ln) > _MAX_LINE)
    problems = []
    if tabs:
        problems.append(f"{tabs} tab-indented line(s)")
    if trailing:
        problems.append(f"{trailing} line(s) with trailing whitespace")
    if long_lines:
        problems.append(f"{long_lines} line(s) over {_MAX_LINE} chars")
    if not problems:
        return []
    return [
        Finding(
            severity=Severity.Minor.value,
            category="style",
            explanation="Style issues: " + "; ".join(problems) + ".",
            confidence=0.7,
            affected_files=[edit.file_path],
            suggested_fix="Run the formatter/linter (spaces, trim whitespace, wrap long lines).",
        )
    ]


def check_maintainability(edit) -> list[Finding]:
    if not edit.content.strip():
        return []
    try:
        from review.metrics import analyse
    except Exception:  # pragma: no cover - defensive
        return []
    metrics = analyse(edit.content)
    if metrics.maintainability_index >= 40 and metrics.max_complexity <= 15:
        return []
    reasons = []
    if metrics.maintainability_index < 40:
        reasons.append(f"maintainability index {metrics.maintainability_index:.0f} (<40)")
    if metrics.max_complexity > 15:
        reasons.append(f"max cyclomatic complexity {metrics.max_complexity} (>15)")
    return [
        Finding(
            severity=Severity.Minor.value,
            category="maintainability",
            explanation="Low maintainability: " + "; ".join(reasons) + ".",
            confidence=0.5,
            affected_files=[edit.file_path],
            suggested_fix="Split large functions; reduce branching.",
            metadata={"maintainability_index": metrics.maintainability_index},
        )
    ]


# ── orchestration ────────────────────────────────────────────────────────────────

def run_all(edit, ctx: RepoContext | None) -> list[Finding]:
    """Run every deterministic check on one edit.

    A syntax error short-circuits the rest (nothing else can parse the file).
    """
    syntax = check_syntax(edit)
    if syntax:
        return syntax
    findings: list[Finding] = []
    findings += check_regression(edit, ctx)
    findings += check_missing_tests(edit, ctx)
    findings += check_duplication(edit, ctx)
    findings += check_unnecessary(edit, ctx)
    findings += check_architecture(edit, ctx)
    findings += check_style(edit)
    findings += check_maintainability(edit)
    return findings

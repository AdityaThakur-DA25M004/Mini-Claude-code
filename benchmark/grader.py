"""Ground-truth correctness grading for benchmark tasks.

The benchmark's ``correctness`` metric was previously derived only from whether a
run happened to emit a ``TestRun``/``PatchApplied`` telemetry event carrying
``passed=True``. That conflated "the agent chose to run a test that passed" with
"the agent actually solved the task", and could never report a *failure* (it was
``1.0`` or ``None``, never ``0.0``).

This module grades the task the way a real benchmark does — it runs the task's
**own committed test suite** against the repository the agent just edited, and
returns a real pass/fail. Grading is done on a throwaway copy of the repository
(see ``benchmark.executor``), so the committed fixtures are never mutated.

Grading strategy, in order of strength:

1. **pytest** — if the task repository ships tests (a ``tests/`` dir or any
   ``test_*.py`` / ``*_test.py`` file), run them. Exit 0 → ``1.0``; a genuine
   test failure → ``0.0``; "no tests collected" (pytest exit 5) falls through.
2. **keywords** — else, if ``expected.json`` lists ``keywords``, pass iff every
   keyword appears somewhere in the (edited) repository's text files.
3. **unmeasurable** — else ``None`` (honestly unknown, not zero).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from evaluation.models import EvalTask
from utils.logger import get_logger

logger = get_logger(__name__)

# pytest exit codes: 0 = all passed, 1 = tests failed, 5 = no tests collected.
_PYTEST_NO_TESTS = 5


@dataclass(slots=True)
class GradeResult:
    """Outcome of grading one run's edited repository."""

    score: float | None  # 1.0 pass, 0.0 fail, None unmeasurable
    method: str  # "pytest" | "keywords" | "none"
    detail: str = ""


def _has_tests(repo_path: Path) -> bool:
    if (repo_path / "tests").is_dir():
        return True
    for p in repo_path.rglob("*.py"):
        name = p.name
        if name.startswith("test_") or name.endswith("_test.py"):
            return True
    return False


def _grade_pytest(repo_path: Path) -> GradeResult | None:
    """Run the repo's test suite. Returns None if no tests were collected."""
    from agent.workspace.test_runner import run_tests

    result = run_tests(repo_path)
    if result.exit_code == _PYTEST_NO_TESTS:
        return None  # nothing to measure — fall through to keywords
    tail = (result.stdout or result.stderr or "").strip()[-300:]
    return GradeResult(
        score=1.0 if result.passed else 0.0,
        method="pytest",
        detail=f"exit={result.exit_code} {tail}",
    )


def _grade_keywords(repo_path: Path, task: EvalTask) -> GradeResult | None:
    """Pass iff every expected keyword appears in the repo's text files."""
    expected_path = repo_path / task.expected
    if not expected_path.is_file():
        return None
    try:
        expected = json.loads(expected_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    keywords = expected.get("keywords")
    if not isinstance(keywords, list) or not keywords:
        return None

    haystack = []
    for p in repo_path.rglob("*"):
        # Skip the expectation file itself: it *contains* the keyword list, so
        # scanning it would make every keyword trivially self-match and the
        # check could never fail.
        if p.resolve() == expected_path.resolve():
            continue
        if p.is_file() and p.suffix in {".py", ".md", ".txt", ".json", ".rst"}:
            try:
                haystack.append(p.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError):
                continue
    blob = "\n".join(haystack)
    missing = [k for k in keywords if str(k) not in blob]
    return GradeResult(
        score=0.0 if missing else 1.0,
        method="keywords",
        detail=f"missing={missing}" if missing else "all keywords present",
    )


def grade_repo(repo_path: Path | None, task: EvalTask) -> GradeResult:
    """Grade the task against *repo_path* (the agent's edited working copy).

    Never raises — a grading crash yields an unmeasurable ``None`` so one bad
    cell never sinks a sweep.
    """
    if repo_path is None or not Path(repo_path).is_dir():
        return GradeResult(None, "none", "no repository to grade")
    repo_path = Path(repo_path)
    try:
        if _has_tests(repo_path):
            graded = _grade_pytest(repo_path)
            if graded is not None:
                return graded
        graded = _grade_keywords(repo_path, task)
        if graded is not None:
            return graded
    except Exception as exc:  # noqa: BLE001 - grading must never crash the sweep
        logger.warning("grade_failed", task=task.id, error=str(exc))
        return GradeResult(None, "none", f"grade error: {exc}")
    return GradeResult(None, "none", "no tests or keywords to grade against")

"""Unit tests for ``benchmark.grader`` — the ground-truth correctness grader.

The grader is the linchpin of the benchmark's ``correctness`` metric: it decides
whether a run is a real pass (``1.0``) or a real failure (``0.0``) by running the
task's *own* committed test suite against the agent's edited working copy. Before
it existed, ``correctness`` was derived from telemetry and could only ever be
``1.0`` or ``None`` — never ``0.0`` — so it could not distinguish a solved task
from an unsolved one.

These tests pin the whole contract end-to-end (real pytest subprocesses, no
mocks):

* pytest branch is **bidirectional** — passing code → ``1.0``, wrong code → ``0.0``
  (this is what proves the metric can actually fail, not just rubber-stamp);
* a broken/uncollectable test never scores ``1.0`` and never raises (a grading
  crash must not sink a sweep);
* "no tests collected" and "nothing to grade" are reported as ``None``
  (honestly unmeasurable) — never a silent ``0.0``;
* the keyword fallback fires only when there are no tests.
"""

from __future__ import annotations

from pathlib import Path

from benchmark.grader import GradeResult, grade_repo
from evaluation.models import EvalTask

# A passing and a failing test share this same assertion; only solution.py differs,
# so the grader's verdict is attributable entirely to the implementation.
_TEST_ADD = (
    "from solution import add\n\n\ndef test_add():\n    assert add(2, 2) == 4\n"
)


def _task(**kw) -> EvalTask:
    base = {
        "id": "t_grader",
        "category": "code_generation",
        "description": "grade fixture",
        "difficulty": "easy",
    }
    base.update(kw)
    return EvalTask(**base)


def _repo(tmp_path: Path, files: dict[str, str]) -> Path:
    repo = tmp_path / "repository"
    repo.mkdir()
    for rel, content in files.items():
        p = repo / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    return repo


# ── pytest branch: the real path, verified in both directions ────────────────

def test_pytest_pass_scores_one(tmp_path):
    repo = _repo(tmp_path, {
        "solution.py": "def add(a, b):\n    return a + b\n",
        "test_solution.py": _TEST_ADD,
    })
    result = grade_repo(repo, _task())
    assert result.method == "pytest"
    assert result.score == 1.0


def test_pytest_wrong_answer_scores_zero(tmp_path):
    # Same test, a genuinely wrong implementation → must fail. This is the case
    # the old telemetry-based metric could never produce.
    repo = _repo(tmp_path, {
        "solution.py": "def add(a, b):\n    return a - b\n",
        "test_solution.py": _TEST_ADD,
    })
    result = grade_repo(repo, _task())
    assert result.method == "pytest"
    assert result.score == 0.0


def test_pytest_stub_returning_none_scores_zero(tmp_path):
    # Mirrors the manual grader validation (empty/stub implementation → 0.0).
    repo = _repo(tmp_path, {
        "solution.py": "def add(a, b):\n    return None\n",
        "test_solution.py": _TEST_ADD,
    })
    result = grade_repo(repo, _task())
    assert result.method == "pytest"
    assert result.score == 0.0


def test_uncollectable_test_never_passes_and_never_raises(tmp_path):
    # A test module that errors on import (pytest exit 2) must not be scored as a
    # pass, and the grader must swallow it into a GradeResult rather than raise —
    # one bad cell can never kill the sweep.
    repo = _repo(tmp_path, {
        "solution.py": "def add(a, b):\n    return a + b\n",
        "test_solution.py": "import totally_missing_module_xyz  # noqa\n",
    })
    result = grade_repo(repo, _task())
    assert isinstance(result, GradeResult)
    assert result.score != 1.0  # never a false pass


def test_no_tests_collected_is_unmeasurable(tmp_path):
    # File is named like a test (so _has_tests is True) but contains no test
    # functions → pytest exit 5 → grader must report None, not 0.0.
    repo = _repo(tmp_path, {
        "solution.py": "x = 1\n",
        "test_solution.py": "# no test functions here\nVALUE = 1\n",
    })
    result = grade_repo(repo, _task())
    assert result.score is None


# ── keyword fallback: only when the task ships no tests ───────────────────────

def test_keywords_present_scores_one(tmp_path):
    # No test files → grader falls back to keyword presence in repo text.
    repo = _repo(tmp_path, {
        "app.py": "def handler():\n    return 'ok'\n",
        "expected.json": '{"keywords": ["handler"]}',
    })
    result = grade_repo(repo, _task())
    assert result.method == "keywords"
    assert result.score == 1.0


def test_keywords_missing_scores_zero(tmp_path):
    # A keyword absent from the repo's source → 0.0. This can only be verified
    # because the grader excludes expected.json from its own search text;
    # otherwise the keyword would self-match inside expected.json and never fail.
    repo = _repo(tmp_path, {
        "app.py": "def handler():\n    return 'ok'\n",
        "expected.json": '{"keywords": ["handler", "absent_keyword"]}',
    })
    result = grade_repo(repo, _task())
    assert result.method == "keywords"
    assert result.score == 0.0


# ── unmeasurable → None (honest unknown, never a silent zero) ─────────────────

def test_no_tests_and_no_keywords_is_unmeasurable(tmp_path):
    repo = _repo(tmp_path, {"app.py": "x = 1\n"})
    result = grade_repo(repo, _task())
    assert result.score is None
    assert result.method == "none"


def test_missing_repo_dir_is_unmeasurable(tmp_path):
    result = grade_repo(tmp_path / "does_not_exist", _task())
    assert result.score is None
    assert result.method == "none"


def test_none_repo_is_unmeasurable(tmp_path):
    result = grade_repo(None, _task())
    assert result.score is None
    assert result.method == "none"

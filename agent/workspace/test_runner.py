"""Run a project's test suite after a patch is applied.

Used by the patch workflow: apply → run tests → keep or rollback.
Runs pytest in a subprocess scoped to the workspace, with a timeout.
"""

from __future__ import annotations

import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from config import settings
from utils.logger import get_logger

logger = get_logger(__name__)


@dataclass(slots=True)
class TestRunResult:
    """Outcome of running the project test suite."""

    passed: bool
    exit_code: int
    stdout: str
    stderr: str
    duration_s: float
    timed_out: bool = False

    @property
    def summary(self) -> str:
        if self.timed_out:
            return "⏱ Tests timed out"
        return "✅ Tests passed" if self.passed else "❌ Tests failed"


def run_tests(
    workspace_root: str | Path,
    test_path: str = "",
    timeout_s: int | None = None,
) -> TestRunResult:
    """Run pytest inside the workspace.

    Args:
        workspace_root: Directory to run tests in (the project root).
        test_path: Optional specific test file/dir relative to the root.
        timeout_s: Kill the run after this many seconds.
    """
    root = Path(workspace_root).resolve()
    timeout = timeout_s or max(60, settings.sandbox_timeout_s * 3)

    cmd = [sys.executable, "-m", "pytest", "-q", "--no-header"]
    if test_path:
        cmd.append(test_path)

    logger.info("test_run_start", root=str(root), test_path=test_path or "<all>")
    started = time.perf_counter()
    try:
        proc = subprocess.run(
            cmd,
            cwd=root,
            text=True,
            capture_output=True,
            timeout=timeout,
            check=False,
        )
        duration = time.perf_counter() - started
        result = TestRunResult(
            passed=proc.returncode == 0,
            exit_code=proc.returncode,
            stdout=proc.stdout,
            stderr=proc.stderr,
            duration_s=round(duration, 2),
        )
        logger.info(
            "test_run_done",
            passed=result.passed,
            exit_code=result.exit_code,
            duration_s=result.duration_s,
        )
        return result
    except subprocess.TimeoutExpired as exc:
        duration = time.perf_counter() - started
        logger.warning("test_run_timeout", timeout_s=timeout)
        return TestRunResult(
            passed=False,
            exit_code=124,
            stdout=exc.stdout or "" if isinstance(exc.stdout, str) else "",
            stderr="Test run timed out.",
            duration_s=round(duration, 2),
            timed_out=True,
        )


def apply_patch_and_test(
    workspace,
    proposal,
    test_path: str = "",
    auto_rollback: bool = True,
):
    """Apply a patch, run tests, and roll back automatically on failure.

    This is the heart of the patch workflow:
        propose → (user approves) → apply → test → keep or rollback.

    Args:
        workspace: A Workspace instance.
        proposal: A PatchProposal (already approved by the user).
        test_path: Optional specific tests to run.
        auto_rollback: If True, revert all changes when tests fail.

    Returns:
        Tuple of (TestRunResult, written_paths, rolled_back: bool).
    """
    written = workspace.apply(proposal)
    result = run_tests(workspace.root, test_path)

    rolled_back = False
    if not result.passed and auto_rollback:
        workspace.rollback()
        rolled_back = True
        logger.info("patch_auto_rollback", reason="tests_failed", files=len(written))
    else:
        workspace.clear_backups()

    return result, written, rolled_back

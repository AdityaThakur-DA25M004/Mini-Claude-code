"""Run generated code inside a Docker sandbox with a subprocess fallback."""

from __future__ import annotations

import subprocess
import tempfile
import time
from dataclasses import asdict, dataclass
from pathlib import Path

from config import settings
from utils.logger import get_logger

logger = get_logger(__name__)
SANDBOX_IMAGE = "code-sandbox:latest"


@dataclass(slots=True)
class ExecResult:
    """Result of executing generated code."""

    stdout: str
    stderr: str
    exit_code: int
    duration_s: float
    timed_out: bool = False
    backend: str = "subprocess"

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def _docker_available() -> bool:
    try:
        import docker as docker_sdk

        client = docker_sdk.from_env()
        client.images.get(SANDBOX_IMAGE)
        return True
    except Exception:
        return False


def _subprocess_limits() -> None:
    """Apply soft resource caps in the child process (POSIX only).

    Not a security boundary — Docker is — but it stops accidental fork bombs
    and memory exhaustion when developing without Docker.
    """
    try:
        import resource

        resource.setrlimit(resource.RLIMIT_NPROC, (64, 64))                 # type: ignore[attr-defined]  # POSIX-only; max processes
        resource.setrlimit(resource.RLIMIT_AS, (512 * 1024**2,) * 2)        # type: ignore[attr-defined]  # POSIX-only; 512MB memory
        resource.setrlimit(resource.RLIMIT_FSIZE, (16 * 1024**2,) * 2)      # type: ignore[attr-defined]  # POSIX-only; 16MB max file
    except Exception:
        pass  # Windows or restricted env — limits unavailable


def _run_subprocess(code: str, tests: str, timeout_s: int) -> ExecResult:
    """Run code in an isolated temp directory with soft resource limits.

    WARNING: this fallback offers far weaker isolation than the Docker
    backend. It exists for development convenience only.
    """
    logger.warning("sandbox_fallback_subprocess", isolation="weak")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "main.py"
        path.write_text(f"{code}\n\n{tests}\n", encoding="utf-8")
        started = time.perf_counter()
        try:
            import sys

            proc = subprocess.run(
                [sys.executable, "-I", str(path)],   # -I: isolated mode, ignores env/site
                cwd=tmp,
                text=True,
                capture_output=True,
                timeout=timeout_s,
                check=False,
                preexec_fn=_subprocess_limits if hasattr(__import__("os"), "fork") else None,
            )
            return ExecResult(proc.stdout, proc.stderr, proc.returncode, time.perf_counter() - started)
        except subprocess.TimeoutExpired as exc:
            logger.warning("sandbox_timeout", timeout_s=timeout_s)
            out = exc.stdout if isinstance(exc.stdout, str) else ""
            err = exc.stderr if isinstance(exc.stderr, str) else ""
            return ExecResult(out, err, 124, time.perf_counter() - started, True)


def _run_docker(code: str, tests: str, timeout_s: int) -> ExecResult:
    """Run code in the configured Docker sandbox image."""

    import docker as docker_sdk

    client = docker_sdk.from_env()
    script = f"{code}\n\n{tests}\n"
    started = time.perf_counter()
    container = None
    try:
        container = client.containers.run(
            SANDBOX_IMAGE,
            command=["python", "-c", script],
            network_disabled=True,
            read_only=True,
            tmpfs={"/workspace": "size=64m,exec"},
            mem_limit="256m",
            nano_cpus=1_000_000_000,
            pids_limit=64,          # blocks fork bombs
            security_opt=["no-new-privileges"],
            detach=True,
            remove=False,
        )
        try:
            result = container.wait(timeout=timeout_s)
            exit_code = int(result.get("StatusCode", 1))
            stdout = container.logs(stdout=True, stderr=False).decode("utf-8", errors="replace")
            stderr = container.logs(stdout=False, stderr=True).decode("utf-8", errors="replace")
            return ExecResult(stdout, stderr, exit_code, time.perf_counter() - started, backend="docker")
        except Exception:
            container.kill()
            return ExecResult("", "Execution timed out.", 124, time.perf_counter() - started, True, "docker")
    finally:
        if container is not None:
            try:
                container.remove(force=True)
            except Exception:
                pass


def run_python(code: str, tests: str = "", timeout_s: int | None = None) -> ExecResult:
    """Run Python code plus optional tests in the safest available backend."""

    timeout = timeout_s or settings.sandbox_timeout_s
    if _docker_available():
        return _run_docker(code, tests, timeout)
    return _run_subprocess(code, tests, timeout)


execute = run_python

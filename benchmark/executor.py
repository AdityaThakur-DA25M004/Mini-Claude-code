"""Execution backends for the benchmark.

An *executor* runs one task under the currently-applied mode and returns the
:class:`RunOutcome` plus the Historian events the run emitted. The benchmark
runner owns the mode flag context; the executor only has to run the task and
capture telemetry.

:func:`default_executor` reuses the *exact* production path the evaluation
framework already exercises — the shared prompt pipeline and ``graph.invoke`` —
and captures events through the existing :class:`EvalTracer`, so the benchmark
measures a real run, not a reimplementation. It is intentionally free of the
pricing/report machinery in ``evaluation.runner`` so a suite can sweep many
(task × mode) cells cheaply.

Tests inject a lightweight fake executor that publishes synthetic events, so the
whole framework is exercisable offline with no API key.
"""

from __future__ import annotations

import os
import shutil
import tempfile
import time
from pathlib import Path
from typing import Protocol

from agent.historian.events import Event
from benchmark.metrics import RunOutcome
from benchmark.modes import ExecutionMode
from evaluation.models import EvalTask
from evaluation.task_loader import resolve_task_repo
from utils.logger import get_logger

logger = get_logger(__name__)


class Executor(Protocol):
    """Runs a task under the active mode and returns (events, outcome)."""

    def __call__(
        self, task: EvalTask, mode: ExecutionMode, run_id: str
    ) -> tuple[list[Event], RunOutcome]: ...


def default_executor(
    task: EvalTask, mode: ExecutionMode, run_id: str
) -> tuple[list[Event], RunOutcome]:
    """Run *task* through the real agent graph, capturing Historian events.

    Mirrors ``evaluation.runner.EvalRunner._run_once`` (prompt assembly, repo
    cwd switch, token/cost extraction) minus reporting/budget, and reuses
    ``EvalTracer`` for event capture. The mode's flags are already applied by the
    caller, so ``graph.invoke`` sees the intended configuration.
    """
    from typing import Any

    from agent.graph import graph
    from agent.historian.bus import get_event_bus
    from agent.historian.context import set_session_id
    from agent.prompt_pipeline import assemble_agent_prompt
    from config import settings
    from evaluation.tracer import EvalTracer
    from utils.cost import cost_for_tokens, extract_usage

    tracer = EvalTracer()
    bus = get_event_bus()
    tracer.subscribe(bus)
    set_session_id(run_id)

    # NOTE: os.chdir is process-global, so this executor is safe only when the
    # sweep runs cells sequentially (as BenchmarkRunner does). Do not parallelise
    # cells in-process without switching to a subprocess/worktree per cell.
    #
    # The agent edits files in its working directory, so run it against a
    # throwaway COPY of the fixture, never the committed fixture itself. This
    # both keeps the corpus pristine across a sweep and lets the grader run the
    # task's own test suite against the agent's edits afterwards.
    source_repo = resolve_task_repo(task)
    repo_path: Path | None = None
    old_cwd: Path | None = None
    tmp_dir: str | None = None
    if source_repo is not None:
        old_cwd = Path.cwd()
        tmp_dir = tempfile.mkdtemp(prefix="bench_")
        repo_path = Path(tmp_dir) / source_repo.name
        shutil.copytree(
            source_repo,
            repo_path,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache"),
        )
        os.chdir(repo_path)
        files = sorted(str(p.relative_to(repo_path)) for p in repo_path.rglob("*") if p.is_file())
        file_list = "\n".join(f"  - {f}" for f in files) or "  (none)"
        prompt = (
            f"Working directory: {repo_path}\n"
            f"Files available:\n{file_list}\n\n"
            f"Rules:\n"
            f"- Use read_file(<filename>) to read any file above\n"
            f"- Use edit_file(file_path=<filename>, content=<full new content>) "
            f"to overwrite a file with changes\n\n"
            f"{task.description}"
        )
    else:
        prompt = task.description

    enriched = assemble_agent_prompt(
        prompt,
        repo_path=repo_path,
        run_id=run_id,
    )
    state: dict[str, Any] = {
        "messages": [{"role": "user", "content": enriched}],
        "correction_count": 0,
        "session_id": run_id,
    }

    # LangGraph's default recursion_limit is 25 graph-node steps. With the
    # reasoning loop on, each iteration spans ~4 nodes (model→tools→observe→
    # reflect), so a weaker/slower model that loops more can hit 25 in ~6
    # iterations and crash *before* the loop's own bounded guards
    # (max_iterations / max_tool_rounds / stagnation) engage. Give the graph
    # enough headroom that those logical guards always win, keyed off the caps
    # themselves so lowering a cap still works.
    recursion_limit = max(50, (settings.max_iterations + settings.max_tool_rounds) * 4 + 20)

    outcome = RunOutcome()
    t0 = time.perf_counter()
    final_state: dict[str, Any] = {}
    try:
        final_state = graph.invoke(state, config={"recursion_limit": recursion_limit})
        outcome.success = True
    except Exception as exc:  # noqa: BLE001 - record, never crash the sweep
        outcome.error = str(exc)
        logger.warning("benchmark_run_failed", task=task.id, mode=mode.name, error=str(exc))
    finally:
        outcome.total_ms = (time.perf_counter() - t0) * 1000
        tracer.unsubscribe(bus)
        if old_cwd is not None:
            os.chdir(old_cwd)
        # Grade the agent's edited working copy against the task's own tests
        # (ground truth), then discard the copy. Grading never raises.
        if repo_path is not None:
            from benchmark.grader import grade_repo

            graded = grade_repo(repo_path, task)
            outcome.correctness = graded.score
            logger.info(
                "benchmark_graded",
                task=task.id,
                mode=mode.name,
                method=graded.method,
                score=graded.score,
            )
        if tmp_dir is not None:
            shutil.rmtree(tmp_dir, ignore_errors=True)

    messages = final_state.get("messages", [])
    outcome.final_state = final_state
    outcome.response = _last_response(messages)
    it, ot = _tokens(messages, extract_usage)
    outcome.input_tokens, outcome.output_tokens = it, ot
    cost = final_state.get("cost_usd") or 0.0
    # Only derive cost from a public price sheet when talking to the real hosted
    # API. Against a local/self-hosted endpoint (anthropic_base_url set) the
    # model isn't in the price sheet, so pricing it at Claude rates would be
    # fiction — report 0.0 instead of a made-up number.
    base_url = getattr(settings, "anthropic_base_url", "")
    if not cost and (it or ot) and not base_url:
        cost = cost_for_tokens(
            getattr(settings, "anthropic_model", "claude-3-5-sonnet-latest"), it, ot
        )
    outcome.cost = float(cost)

    return tracer.events, outcome


def _last_response(messages: list[object]) -> str:
    for msg in reversed(messages):
        if isinstance(msg, dict):
            role, content = msg.get("role", ""), str(msg.get("content", ""))
        else:
            role = getattr(msg, "type", "") or getattr(msg, "role", "")
            content = str(getattr(msg, "content", ""))
        if role in ("assistant", "ai") or "AIMessage" in type(msg).__name__:
            return content
    return ""


def _tokens(messages: list[object], extract_usage) -> tuple[int, int]:
    for msg in reversed(messages):
        it, ot = extract_usage(msg)
        if it or ot:
            return it, ot
    return 0, 0

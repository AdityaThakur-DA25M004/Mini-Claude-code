"""Evaluation runner: executes tasks through the real production pipeline.

The runner is an observer — it never modifies production code.  It:
1. Subscribes EvalTracer to the global EventBus
2. Calls graph.invoke (the real pipeline entry point) with the task description
3. Collects events, token usage, and cost from the final AgentState
4. Delegates reporting to MetricsCollector + ReportGenerator

CLI usage::

    python -m evaluation.runner --task rename_auth_service --trace --report
    python -m evaluation.runner --list
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from config import settings
from evaluation.metrics import MetricsCollector
from evaluation.models import EvalResult, EvalTask
from evaluation.pricing import PricingCalculator
from evaluation.report import ReportGenerator
from evaluation.task_loader import (
    list_task_ids,
    load_all_tasks,
    load_task,
    resolve_task_repo,
)
from evaluation.tracer import EvalTracer
from utils.cost import cost_for_tokens, extract_usage

RUNS_DIR: Path = Path("runs")


class EvalRunner:
    """Orchestrates evaluation of a single task through the production pipeline."""

    def __init__(
        self,
        *,
        runs_dir: Path = RUNS_DIR,
        pricing: PricingCalculator | None = None,
    ) -> None:
        self._runs_dir = runs_dir
        self._pricing = pricing or PricingCalculator(
            summary_path=runs_dir / "summary.json"
        )
        self._collector = MetricsCollector()
        self._reporter = ReportGenerator()

    def run(
        self,
        task: EvalTask,
        *,
        trace: bool = True,
        report: bool = True,
        repeat: int = 1,
    ) -> EvalResult:
        """Run *task* once (plus ``repeat-1`` additional repetitions).

        Raises RuntimeError if the budget is exhausted before the first run.
        """
        if not self._pricing.can_run():
            remaining = self._pricing.remaining_budget()
            threshold = self._pricing.stop_threshold
            raise RuntimeError(
                f"Budget exhausted. Remaining: ${remaining:.4f} < threshold ${threshold:.2f}"
            )

        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        run_dir = self._runs_dir / stamp
        run_id = f"{stamp}_{task.id[:20]}"

        result = self._run_once(task, run_id, run_dir, trace=trace, report=report)

        for i in range(1, repeat):
            if not self._pricing.can_run():
                break
            r_stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            self._run_once(
                task,
                f"{r_stamp}_{task.id[:20]}_r{i + 1}",
                self._runs_dir / f"{r_stamp}_r{i + 1}",
                trace=trace,
                report=report,
            )

        return result

    # ── internals ─────────────────────────────────────────────────────────────

    def _run_once(
        self,
        task: EvalTask,
        run_id: str,
        run_dir: Path,
        *,
        trace: bool,
        report: bool,
    ) -> EvalResult:
        from agent.graph import graph  # deferred to avoid circular import at module load
        from agent.historian.bus import get_event_bus
        from agent.historian.context import set_session_id

        tracer = EvalTracer()
        bus = get_event_bus()
        tracer.subscribe(bus)
        set_session_id(run_id)

        # Switch into the task's repository fixture. resolve_task_repo raises if a
        # declared fixture is missing (rather than silently running the agent
        # against an empty dir and reporting meaningless results).
        repo_path = resolve_task_repo(task)
        old_cwd: Path | None = None
        if repo_path is not None:
            old_cwd = Path.cwd()
            os.chdir(repo_path)
            files = sorted(
                str(p.relative_to(repo_path))
                for p in repo_path.rglob("*") if p.is_file()
            )
            file_list = "\n".join(f"  - {f}" for f in files) or "  (none)"
            prompt = (
                f"Working directory: {repo_path}\n"
                f"Files available:\n{file_list}\n\n"
                f"Rules:\n"
                f"- Use read_file(<filename>) to read any file above\n"
                f"- Use edit_file(file_path=<filename>, content=<full new content>) "
                f"to overwrite a file with changes\n"
                f"- Do NOT use write_and_test, retrieve_context, index_repo, "
                f"or create new helper scripts\n\n"
                f"{task.description}"
            )
        else:
            prompt = task.description

        # ── V2.1 pipeline stages: enrich via the shared canonical path ───────────
        # Same helper the CLI (main.py) uses, so the eval measures exactly the
        # prompt a production run would build.
        from agent.prompt_pipeline import assemble_agent_prompt

        enriched_prompt = assemble_agent_prompt(
            prompt,
            repo_path=repo_path,
            run_id=run_id,
        )
        # ── end V2.1 stages ──────────────────────────────────────────────────────

        state: dict[str, Any] = {
            "messages": [{"role": "user", "content": enriched_prompt}],
            "correction_count": 0,
        }

        success = False
        error = ""
        final_state: dict[str, Any] = {}

        t0 = time.perf_counter()
        try:
            final_state = graph.invoke(state)
            success = True
        except Exception as exc:  # noqa: BLE001
            error = str(exc)
        finally:
            total_ms = (time.perf_counter() - t0) * 1000
            tracer.unsubscribe(bus)
            if old_cwd is not None:
                os.chdir(old_cwd)

        # Extract last assistant response
        messages = final_state.get("messages", [])
        response = _extract_response(messages)

        # Extract token usage from the most recent AIMessage
        input_tokens, output_tokens = _extract_tokens(messages)

        # Cost: prefer state.cost_usd (accumulated by call_model), fall back to estimate
        cost: float = final_state.get("cost_usd") or 0.0
        if not cost and (input_tokens or output_tokens):
            cost = cost_for_tokens(
                getattr(settings, "anthropic_model", "claude-3-5-sonnet-latest"),
                input_tokens,
                output_tokens,
            )
        self._pricing.record_run(cost)

        metrics = self._collector.build(
            task.id,
            run_id,
            tracer,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            estimated_cost=cost,
            total_time_ms=total_ms,
            success=success,
            tests_passed=tracer.tests_passed(),
        )
        scores = self._collector.score(metrics, tracer.events)
        events_dicts = tracer.events_as_dicts()

        result = EvalResult(
            run_id=run_id,
            task_id=task.id,
            run_dir=str(run_dir),
            success=success,
            error=error,
            # build_stages() returns dicts (also used verbatim in trace.json);
            # Pydantic coerces them to StageTrace on construction.
            stages=tracer.build_stages(),  # type: ignore[arg-type]
            events=events_dicts,
            prompt=prompt,
            response=response,
            metrics=metrics,
            scores=scores,
        )

        if trace or report:
            self._reporter.write_all(result, metrics, scores, run_dir, events_dicts)
            self._reporter.update_summary(
                self._runs_dir, metrics, scores, result, self._pricing
            )

        return result


# ── helpers ───────────────────────────────────────────────────────────────────


def _extract_response(messages: list[Any]) -> str:
    for msg in reversed(messages):
        content = ""
        if isinstance(msg, dict):
            role = msg.get("role", "")
            content = str(msg.get("content", ""))
        else:
            role = getattr(msg, "type", "") or getattr(msg, "role", "")
            content = str(getattr(msg, "content", ""))
        if role in ("assistant", "ai") or "AIMessage" in type(msg).__name__:
            return content
    return ""


def _extract_tokens(messages: list[Any]) -> tuple[int, int]:
    for msg in reversed(messages):
        it, ot = extract_usage(msg)
        if it or ot:
            return it, ot
    return 0, 0


# ── CLI ───────────────────────────────────────────────────────────────────────


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="python -m evaluation.runner",
        description="MVP Agent Evaluation Framework",
    )
    p.add_argument("--task", metavar="ID", help="Task ID to run (default: all tasks)")
    p.add_argument("--trace", action="store_true", default=True, help="Save trace files")
    p.add_argument("--report", action="store_true", default=True, help="Generate reports")
    p.add_argument(
        "--budget", type=float, default=4.0, metavar="USD",
        help="Maximum spend in USD (default: 4.00)"
    )
    p.add_argument(
        "--repeat", type=int, default=1, metavar="N",
        help="Repeat each task N times (default: 1)"
    )
    p.add_argument("--list", action="store_true", help="List available task IDs and exit")
    p.add_argument(
        "--report-aggregate", action="store_true",
        help="After running, print a per-category pass-rate table and write runs/aggregate.json",
    )
    return p


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)

    if args.list:
        ids = list_task_ids()
        if not ids:
            print("No tasks found.")
        for tid in ids:
            print(tid)
        return 0

    pricing = PricingCalculator(max_budget=args.budget)
    runner = EvalRunner(pricing=pricing)

    tasks: list[EvalTask]
    if args.task:
        try:
            tasks = [load_task(args.task)]
        except FileNotFoundError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
    else:
        tasks = load_all_tasks()

    if not tasks:
        print("No tasks found.", file=sys.stderr)
        return 1

    failed_count = 0
    records: list[dict[str, Any]] = []
    for task in tasks:
        if not pricing.can_run():
            print(
                f"Budget stop: ${pricing.remaining_budget():.4f} remaining "
                f"(threshold ${pricing.stop_threshold:.2f})"
            )
            break
        print(f"\nRunning [{task.category}/{task.difficulty}] {task.id}")
        try:
            result = runner.run(
                task, trace=args.trace, report=args.report, repeat=args.repeat
            )
        except RuntimeError as exc:
            print(f"  [FAIL] Runtime error: {exc}", file=sys.stderr)
            failed_count += 1
            continue

        cost = result.metrics.estimated_cost if result.metrics else 0.0
        score = result.scores.overall_score if result.scores else 0.0
        status = "[OK]" if result.success else "[FAIL]"
        print(
            f"  {status}  cost=${cost:.4f}  score={score}/10  "
            f"run_dir={result.run_dir}"
        )
        records.append({
            "category": task.category,
            "task_id": task.id,
            "success": result.success,
            "overall_score": score,
        })
        if not result.success:
            failed_count += 1

    if args.report_aggregate and records:
        from evaluation.report import format_aggregate_report, write_aggregate

        agg = write_aggregate(records, RUNS_DIR / "aggregate.json")
        print("\n" + format_aggregate_report(agg))
        print(f"\nWrote aggregate baseline to {RUNS_DIR / 'aggregate.json'}")

    print(
        f"\nBudget remaining: ${pricing.remaining_budget():.4f} / ${pricing.max_budget:.2f}"
    )
    return 0 if failed_count == 0 else 1


if __name__ == "__main__":
    sys.exit(main())

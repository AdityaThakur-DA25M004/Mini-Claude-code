"""Run HumanEval-style problems through the agent."""

from __future__ import annotations

import argparse
import asyncio
import json
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from agent.graph import graph
from config import settings
from sandbox.executor import run_python
from utils.cost import estimate_cost
from utils.logger import get_logger

logger = get_logger(__name__)


@dataclass(slots=True)
class ProblemResult:
    """Result for one evaluation problem."""

    task_id: str
    passed: bool
    iterations: int
    latency_s: float
    cost_usd: float = 0.0
    error: str = ""


@dataclass(slots=True)
class EvalResult:
    """Aggregate evaluation result."""

    pass_at_1: float
    pass_at_k: float
    total: int
    by_problem: list[ProblemResult]
    model: str
    prompt_version: str
    total_cost_usd: float
    cost_per_problem: float


def _extract_code(messages: list[Any]) -> str:
    last = messages[-1]
    content = last.get("content") if isinstance(last, dict) else getattr(last, "content", "")
    return str(content)


async def run_problem(problem: dict[str, Any], max_corrections: int, model: str) -> ProblemResult:
    """Run one problem through the graph and sandbox."""

    started = time.perf_counter()
    # graph.invoke and run_python are blocking; run them in worker threads so
    # the asyncio semaphore provides REAL concurrency instead of serializing.
    state = await asyncio.to_thread(
        graph.invoke,
        {
            "messages": [{"role": "user", "content": problem["prompt"]}],
            "correction_count": 0,
            "language": "python",
        },
    )
    code = _extract_code(state.get("messages", []))
    result = await asyncio.to_thread(
        run_python, code, problem.get("test", ""), settings.sandbox_timeout_s
    )
    cost = estimate_cost(model, problem["prompt"], code)
    latency = time.perf_counter() - started
    iterations = min(max_corrections, state.get("correction_count", 0) + 1)

    # Record this run in the history dashboard store (best-effort).
    try:
        from agent.run_history import RunHistory

        RunHistory().record(
            kind="eval",
            prompt=problem["prompt"][:500],
            model=model,
            tools_used=["generate_code"],
            cost_usd=cost.cost_usd,
            latency_s=latency,
            test_passed=result.exit_code == 0,
            prompt_version=settings.prompt_version,
            metadata={"task_id": str(problem.get("task_id", "unknown")), "iterations": iterations},
        )
    except Exception:
        pass  # history is best-effort, never fail the eval

    return ProblemResult(
        task_id=str(problem.get("task_id", "unknown")),
        passed=result.exit_code == 0,
        iterations=iterations,
        latency_s=latency,
        cost_usd=cost.cost_usd,
        error=result.stderr,
    )


async def run_eval(
    num_problems: int = 164,
    max_corrections: int = 3,
    concurrency: int | None = None,
    model: str | None = None,
) -> EvalResult:
    """Run HumanEval with bounded concurrency."""

    try:
        from datasets import load_dataset

        problems = list(load_dataset("openai/openai_humaneval", split="test"))[:num_problems]
    except Exception:
        problems = [
            {
                "task_id": "local/0",
                "prompt": "Write a Python function add(a, b) that returns their sum.",
                "test": "assert add(1, 2) == 3",
            }
        ][:num_problems]

    sem = asyncio.Semaphore(concurrency or settings.eval_concurrency)

    eval_model = model or settings.anthropic_model

    async def guarded(problem: dict[str, Any]) -> ProblemResult:
        async with sem:
            return await run_problem(problem, max_corrections, eval_model)

    results = await asyncio.gather(*(guarded(p) for p in problems))
    passed = sum(1 for r in results if r.passed)
    total_cost = round(sum(r.cost_usd for r in results), 6)
    return EvalResult(
        pass_at_1=passed / max(1, len(results)),
        pass_at_k=passed / max(1, len(results)),
        total=len(results),
        by_problem=results,
        model=eval_model,
        prompt_version=settings.prompt_version,
        total_cost_usd=total_cost,
        cost_per_problem=round(total_cost / max(1, len(results)), 6),
    )


def save_result(result: EvalResult) -> Path:
    """Save an eval result under evals/results."""

    out_dir = Path("evals/results")
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"run_{int(time.time())}.json"
    path.write_text(json.dumps(asdict(result), indent=2), encoding="utf-8")
    latest = out_dir / "latest.json"
    latest.write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
    update_leaderboard(result)
    return path


def update_leaderboard(result: EvalResult) -> Path:
    """Append an eval result to the model leaderboard."""

    path = Path("evals/leaderboard.json")
    try:
        rows = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        rows = []
    rows.append(
        {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "model": result.model,
            "prompt_version": result.prompt_version,
            "total": result.total,
            "pass_at_1": result.pass_at_1,
            "pass_at_k": result.pass_at_k,
            "total_cost_usd": result.total_cost_usd,
            "cost_per_problem": result.cost_per_problem,
        }
    )
    path.write_text(json.dumps(rows, indent=2), encoding="utf-8")
    return path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--num_problems", type=int, default=5)
    parser.add_argument("--max_corrections", type=int, default=settings.max_corrections)
    parser.add_argument("--concurrency", type=int, default=settings.eval_concurrency)
    parser.add_argument("--model", default=settings.anthropic_model)
    args = parser.parse_args()
    result = asyncio.run(run_eval(args.num_problems, args.max_corrections, args.concurrency, args.model))
    path = save_result(result)
    logger.info("eval_complete", path=str(path), pass_at_1=result.pass_at_1)
    print(path)


if __name__ == "__main__":
    main()

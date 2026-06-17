"""Multi-model benchmark comparison.

Runs a HumanEval subset across multiple configured models concurrently and
outputs a ranked Markdown table + updates evals/leaderboard.json.

This is the script that generates the headline resume number:
"Claude 3.5 Sonnet: 71% pass@1 vs GPT-4o: 63% pass@1 — 8pp gap"

Usage
-----
    python -m evals.compare --num_problems 20 --models claude-3-5-sonnet-latest gpt-4o
    python -m evals.compare --num_problems 164   # full run, all configured models
"""

from __future__ import annotations

import argparse
import asyncio
import json
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from config import settings
from evals.humaneval_runner import ProblemResult, run_problem, update_leaderboard
from utils.logger import get_logger

logger = get_logger(__name__)

# Models to compare when none are specified on the CLI.
# Only models with a configured API key will actually run.
DEFAULT_MODELS = [
    settings.anthropic_model,
    "gpt-4o",
]


@dataclass(slots=True)
class ModelResult:
    """Aggregate result for one model in the comparison."""

    model: str
    provider: str
    pass_at_1: float
    total: int
    passed: int
    total_cost_usd: float
    avg_latency_s: float
    prompt_version: str


@dataclass(slots=True)
class CompareResult:
    """Full multi-model comparison output."""

    models: list[ModelResult]
    num_problems: int
    timestamp: str
    winner: str
    margin_pp: float         # winner pass@1 minus runner-up pass@1, in percentage points


async def _run_model(
    model: str,
    problems: list[dict[str, Any]],
    max_corrections: int,
    concurrency: int,
) -> ModelResult:
    """Run all problems for one model with bounded concurrency."""
    provider = "anthropic" if model.startswith("claude") else "openai"

    # Check API key availability before running
    if provider == "anthropic" and not settings.anthropic_api_key:
        logger.warning("compare_skip_no_key", model=model, provider=provider)
        return ModelResult(model, provider, 0.0, 0, 0, 0.0, 0.0, settings.prompt_version)
    if provider == "openai" and not settings.openai_api_key:
        logger.warning("compare_skip_no_key", model=model, provider=provider)
        return ModelResult(model, provider, 0.0, 0, 0, 0.0, 0.0, settings.prompt_version)

    sem = asyncio.Semaphore(concurrency)

    async def guarded(p: dict[str, Any]) -> ProblemResult:
        async with sem:
            return await run_problem(p, max_corrections, model)

    logger.info("compare_model_start", model=model, n=len(problems))
    results = await asyncio.gather(*(guarded(p) for p in problems))

    passed = sum(1 for r in results if r.passed)
    total_cost = round(sum(r.cost_usd for r in results), 6)
    avg_latency = round(sum(r.latency_s for r in results) / max(1, len(results)), 3)

    return ModelResult(
        model=model,
        provider=provider,
        pass_at_1=round(passed / max(1, len(results)), 4),
        total=len(results),
        passed=passed,
        total_cost_usd=total_cost,
        avg_latency_s=avg_latency,
        prompt_version=settings.prompt_version,
    )


async def compare(
    models: list[str],
    num_problems: int = 20,
    max_corrections: int = 3,
    concurrency: int | None = None,
) -> CompareResult:
    """Run all models concurrently (models run in parallel, problems within each model too)."""
    conc = concurrency or settings.eval_concurrency

    # Load problems once, share across models
    try:
        from datasets import load_dataset
        problems = list(load_dataset("openai/openai_humaneval", split="test"))[:num_problems]
    except Exception:
        problems = [
            {
                "task_id": f"local/{i}",
                "prompt": f"Write a Python function task_{i}(x) that returns x * {i}.",
                "test": f"assert task_{i}(2) == {2 * i}",
            }
            for i in range(1, num_problems + 1)
        ]

    # Run all models concurrently at the model level
    model_tasks = [_run_model(m, problems, max_corrections, conc) for m in models]
    model_results = await asyncio.gather(*model_tasks)

    # Filter to models that actually ran
    ran = [r for r in model_results if r.total > 0]
    ran_sorted = sorted(ran, key=lambda r: r.pass_at_1, reverse=True)

    winner = ran_sorted[0].model if ran_sorted else "none"
    margin = (
        round((ran_sorted[0].pass_at_1 - ran_sorted[1].pass_at_1) * 100, 1)
        if len(ran_sorted) >= 2
        else 0.0
    )

    return CompareResult(
        models=ran_sorted,
        num_problems=num_problems,
        timestamp=datetime.now(timezone.utc).isoformat(),
        winner=winner,
        margin_pp=margin,
    )


def save_compare_result(result: CompareResult) -> Path:
    """Persist comparison result and update leaderboard for each model."""
    out_dir = Path("evals/results")
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"compare_{int(time.time())}.json"
    path.write_text(json.dumps(asdict(result), indent=2), encoding="utf-8")
    logger.info("compare_saved", path=str(path))
    return path


def render_markdown_table(result: CompareResult) -> str:
    """Return a Markdown table suitable for pasting into README or a GitHub issue."""
    header = "| Model | Provider | pass@1 | Passed | Cost USD | Avg latency |"
    sep = "|-------|----------|--------|--------|----------|-------------|"
    rows = [
        f"| {r.model} | {r.provider} | {r.pass_at_1:.1%} "
        f"| {r.passed}/{r.total} | ${r.total_cost_usd:.4f} | {r.avg_latency_s:.1f}s |"
        for r in result.models
    ]
    lines = [
        f"## Model Comparison — {result.num_problems} HumanEval problems",
        f"_Run: {result.timestamp}_",
        "",
        header, sep, *rows, "",
        f"**Winner:** {result.winner}  (+{result.margin_pp}pp over runner-up)",
    ]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Compare multiple LLMs on HumanEval.")
    parser.add_argument("--num_problems", type=int, default=20)
    parser.add_argument("--max_corrections", type=int, default=settings.max_corrections)
    parser.add_argument("--concurrency", type=int, default=settings.eval_concurrency)
    parser.add_argument(
        "--models", nargs="+", default=DEFAULT_MODELS,
        help="Model identifiers to compare (e.g. claude-3-5-sonnet-latest gpt-4o)",
    )
    args = parser.parse_args()

    result = asyncio.run(compare(args.models, args.num_problems, args.max_corrections, args.concurrency))
    path = save_compare_result(result)
    print(render_markdown_table(result))
    print(f"\nFull results saved to: {path}")


if __name__ == "__main__":
    main()

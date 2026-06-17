"""Generate a full eval report: multi-panel chart + Markdown summary.

Reads an eval results JSON (from humaneval_runner) and produces:
  - evals/results/report_chart.png  — 3-panel: pass rate, latency dist, cost
  - evals/results/report.md         — human-readable summary table

Usage
-----
    python -m evals.report                       # uses evals/results/latest.json
    python -m evals.report path/to/results.json
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path
from statistics import mean, median
from typing import Any


@dataclass(slots=True)
class EvalReport:
    """Computed report fields."""

    total: int
    passed: int
    pass_at_1: float
    avg_latency_s: float
    median_latency_s: float
    p95_latency_s: float
    total_cost_usd: float
    cost_per_problem: float
    model: str
    prompt_version: str
    avg_iterations: float


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    k = int(round((pct / 100) * (len(ordered) - 1)))
    return ordered[k]


def compute_report(data: dict[str, Any]) -> EvalReport:
    """Compute report fields from a results dict."""
    rows = data.get("by_problem", [])
    latencies = [r.get("latency_s", 0.0) for r in rows]
    iterations = [r.get("iterations", 1) for r in rows]
    passed = sum(1 for r in rows if r.get("passed"))
    total = data.get("total", len(rows)) or len(rows)

    return EvalReport(
        total=total,
        passed=passed,
        pass_at_1=data.get("pass_at_1", passed / total if total else 0.0),
        avg_latency_s=mean(latencies) if latencies else 0.0,
        median_latency_s=median(latencies) if latencies else 0.0,
        p95_latency_s=_percentile(latencies, 95),
        total_cost_usd=data.get("total_cost_usd", 0.0),
        cost_per_problem=data.get("cost_per_problem", (data.get("total_cost_usd", 0.0) / total) if total else 0.0),
        model=data.get("model", "unknown"),
        prompt_version=data.get("prompt_version", "unknown"),
        avg_iterations=mean(iterations) if iterations else 1.0,
    )


def render_markdown(report: EvalReport) -> str:
    """Return a Markdown summary of the report."""
    return "\n".join([
        f"# Eval Report — {report.model}",
        "",
        f"- **Problems:** {report.total}",
        f"- **Passed:** {report.passed}",
        f"- **pass@1:** {report.pass_at_1:.1%}",
        f"- **Prompt version:** `{report.prompt_version}`",
        "",
        "## Latency",
        f"- Average: {report.avg_latency_s:.2f}s",
        f"- Median: {report.median_latency_s:.2f}s",
        f"- p95: {report.p95_latency_s:.2f}s",
        "",
        "## Cost",
        f"- Total: ${report.total_cost_usd:.4f}",
        f"- Per problem: ${report.cost_per_problem:.4f}",
        "",
        "## Agent",
        f"- Avg correction iterations: {report.avg_iterations:.2f}",
    ])


def render_chart(data: dict[str, Any], report: EvalReport, out_path: Path) -> Path:
    """Write a 3-panel chart (pass rate, latency distribution, cost-per-problem)."""
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt

        rows = data.get("by_problem", [])
        latencies = [r.get("latency_s", 0.0) for r in rows]
        costs = [r.get("cost_usd", 0.0) for r in rows]

        fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(12, 3.5))

        # Panel 1: pass rate
        ax1.bar(["passed", "failed"], [report.passed, report.total - report.passed],
                color=["#2e7d32", "#c62828"])
        ax1.set_title(f"pass@1 = {report.pass_at_1:.0%}")
        ax1.set_ylabel("problems")

        # Panel 2: latency distribution
        if latencies:
            ax2.hist(latencies, bins=min(15, max(3, len(latencies))), color="#1565c0")
            ax2.axvline(report.median_latency_s, color="orange", linestyle="--", label="median")
            ax2.legend()
        ax2.set_title("Latency distribution")
        ax2.set_xlabel("seconds")

        # Panel 3: cost per problem
        if costs:
            ax3.plot(range(1, len(costs) + 1), costs, marker="o", color="#6a1b9a")
        ax3.set_title(f"Cost/problem (total ${report.total_cost_usd:.3f})")
        ax3.set_xlabel("problem #")
        ax3.set_ylabel("USD")

        fig.tight_layout()
        fig.savefig(out_path, dpi=100)
        plt.close(fig)
    except Exception:
        out_path.write_bytes(b"")
    return out_path


def generate(results_path: str | Path) -> tuple[Path, Path]:
    """Generate report.md and report_chart.png from a results JSON.

    Returns (markdown_path, chart_path).
    """
    data = json.loads(Path(results_path).read_text(encoding="utf-8"))
    report = compute_report(data)

    out_dir = Path("evals/results")
    out_dir.mkdir(parents=True, exist_ok=True)

    md_path = out_dir / "report.md"
    md_path.write_text(render_markdown(report), encoding="utf-8")

    chart_path = render_chart(data, report, out_dir / "report_chart.png")
    return md_path, chart_path


def main() -> None:
    results_path = sys.argv[1] if len(sys.argv) > 1 else "evals/results/latest.json"
    if not Path(results_path).exists():
        print(f"No results file at {results_path}. Run `make eval` first.")
        sys.exit(1)
    md_path, chart_path = generate(results_path)
    print(Path(md_path).read_text(encoding="utf-8"))
    print(f"\nChart: {chart_path}")
    print(f"Markdown: {md_path}")


if __name__ == "__main__":
    main()

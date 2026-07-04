"""Metrics reporting for eval results."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from statistics import mean
from typing import Any


@dataclass(slots=True)
class MetricsTracker:
    """Load eval JSON and produce summary artifacts."""

    result_path: str | Path | None = None

    def load(self) -> dict[str, Any]:
        """Load a result JSON file."""

        if self.result_path is None:
            raise ValueError("result_path is required")
        data: dict[str, Any] = json.loads(Path(self.result_path).read_text(encoding="utf-8"))
        return data

    def summarize(self, result: dict[str, Any] | None = None) -> dict[str, Any]:
        """Return summary metrics."""

        data = result or self.load()
        rows = data.get("by_problem", [])
        latencies = [row.get("latency_s", 0.0) for row in rows]
        summary = {
            "total": data.get("total", len(rows)),
            "pass_at_1": data.get("pass_at_1", 0.0),
            "pass_at_k": data.get("pass_at_k", 0.0),
            "avg_latency_s": mean(latencies) if latencies else 0.0,
            "model": data.get("model", "unknown"),
            "prompt_version": data.get("prompt_version", "unknown"),
            "total_cost_usd": data.get("total_cost_usd", 0.0),
            "cost_per_problem": data.get("cost_per_problem", 0.0),
        }
        out_dir = Path("evals/results")
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "metrics_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
        return summary

    def chart(self, result: dict[str, Any] | None = None) -> Path:
        """Write a simple pass-rate chart."""

        data = result or self.load()
        out = Path("evals/results/metrics_chart.png")
        try:
            import matplotlib.pyplot as plt

            plt.figure(figsize=(5, 3))
            plt.bar(["pass@1", "pass@k"], [data.get("pass_at_1", 0), data.get("pass_at_k", 0)])
            plt.ylim(0, 1)
            plt.tight_layout()
            plt.savefig(out)
            plt.close()
        except Exception:
            out.write_bytes(b"")
        return out

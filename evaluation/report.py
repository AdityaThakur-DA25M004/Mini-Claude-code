"""Report generation for evaluation runs.

Writes six artifacts per run into the run directory:
  trace.json    — complete serialised run (events, metrics, scores, prompt, response)
  metrics.json  — flat metrics + scores
  report.md     — human-readable Markdown summary
  report.html   — standalone HTML with inline CSS/JS, no external deps
  prompt.txt    — full prompt text (untruncated)
  response.txt  — full response text (untruncated)

Also maintains runs/summary.json with aggregate statistics.
"""

from __future__ import annotations

import html as _html
import json
from collections import defaultdict
from pathlib import Path
from typing import Any

from evaluation.models import EvalMetrics, EvalResult, EvalSummary, PipelineScores

# ── aggregate (cross-task) reporting ────────────────────────────────────────────
#
# These are pure, module-level helpers so the top-line "how good is the agent"
# number can be computed, tested, and printed without touching the live pipeline.


def aggregate_report(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate per-task results into overall + per-category pass rates.

    Each record must provide ``category`` and ``success`` (bool); ``overall_score``
    (0–10 float) and ``task_id`` are used when present. The return value is a plain
    dict suitable for JSON serialisation and for :func:`format_aggregate_report`.
    """
    by_cat: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for rec in records:
        by_cat[str(rec.get("category", "uncategorized"))].append(rec)

    def _bucket(items: list[dict[str, Any]]) -> dict[str, Any]:
        total = len(items)
        passed = sum(1 for r in items if r.get("success"))
        scores = [float(r.get("overall_score", 0.0) or 0.0) for r in items]
        return {
            "total": total,
            "passed": passed,
            "pass_rate": round(passed / total, 4) if total else 0.0,
            "avg_score": round(sum(scores) / total, 2) if total else 0.0,
        }

    categories = {cat: _bucket(items) for cat, items in sorted(by_cat.items())}
    return {"overall": _bucket(list(records)), "by_category": categories}


def format_aggregate_report(agg: dict[str, Any]) -> str:
    """Render :func:`aggregate_report` output as a Markdown table."""
    overall = agg.get("overall", {})
    lines = [
        "# Agent-Task Evaluation — Aggregate",
        "",
        "| Category | Passed | Total | Pass rate | Avg score |",
        "|----------|--------|-------|-----------|-----------|",
    ]
    for cat, b in agg.get("by_category", {}).items():
        lines.append(
            f"| {cat} | {b['passed']} | {b['total']} | "
            f"{b['pass_rate'] * 100:.1f}% | {b['avg_score']}/10 |"
        )
    lines.append(
        f"| **Overall** | **{overall.get('passed', 0)}** | "
        f"**{overall.get('total', 0)}** | "
        f"**{overall.get('pass_rate', 0.0) * 100:.1f}%** | "
        f"**{overall.get('avg_score', 0.0)}/10** |"
    )
    return "\n".join(lines)


def write_aggregate(records: list[dict[str, Any]], path: Path) -> dict[str, Any]:
    """Compute the aggregate, write it as JSON to *path*, and return it."""
    agg = aggregate_report(records)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(agg, indent=2), encoding="utf-8")
    return agg


class ReportGenerator:
    """Writes all report artifacts for a single evaluation run."""

    def write_all(
        self,
        result: EvalResult,
        metrics: EvalMetrics,
        scores: PipelineScores,
        run_dir: Path,
        events: list[dict[str, Any]],
    ) -> None:
        run_dir.mkdir(parents=True, exist_ok=True)
        self._write_trace_json(result, metrics, scores, events, run_dir)
        self._write_metrics_json(metrics, scores, run_dir)
        self._write_prompt_txt(result.prompt, run_dir)
        self._write_response_txt(result.response, run_dir)
        self._write_report_md(result, metrics, scores, run_dir)
        self._write_report_html(result, metrics, scores, events, run_dir)

    # ── individual artifacts ───────────────────────────────────────────────────

    def _write_trace_json(
        self,
        result: EvalResult,
        metrics: EvalMetrics,
        scores: PipelineScores,
        events: list[dict[str, Any]],
        run_dir: Path,
    ) -> None:
        trace = {
            "run_id": result.run_id,
            "task_id": result.task_id,
            "success": result.success,
            "error": result.error,
            "created_at": result.created_at,
            "prompt": result.prompt,
            "response": result.response,
            "metrics": metrics.model_dump(),
            "scores": scores.model_dump(),
            "stages": result.stages,
            "events": events,
        }
        (run_dir / "trace.json").write_text(
            json.dumps(trace, indent=2, default=str), encoding="utf-8"
        )

    def _write_metrics_json(
        self,
        metrics: EvalMetrics,
        scores: PipelineScores,
        run_dir: Path,
    ) -> None:
        data = {**metrics.model_dump(), "scores": scores.model_dump()}
        (run_dir / "metrics.json").write_text(
            json.dumps(data, indent=2), encoding="utf-8"
        )

    def _write_prompt_txt(self, prompt: str, run_dir: Path) -> None:
        (run_dir / "prompt.txt").write_text(prompt or "", encoding="utf-8")

    def _write_response_txt(self, response: str, run_dir: Path) -> None:
        (run_dir / "response.txt").write_text(response or "", encoding="utf-8")

    def _write_report_md(
        self,
        result: EvalResult,
        metrics: EvalMetrics,
        scores: PipelineScores,
        run_dir: Path,
    ) -> None:
        status = "✓ Success" if result.success else "✗ Failed"
        lines = [
            "# Evaluation Report",
            "",
            f"**Task:** `{result.task_id}`  ",
            f"**Status:** {status}  ",
            f"**Run ID:** `{result.run_id}`  ",
            f"**Error:** {result.error or 'None'}",
            "",
            "## Timeline",
            "",
            "| Stage | Duration |",
            "|-------|----------|",
            f"| Planning | {metrics.planning_time_ms:.1f} ms |",
            f"| Repository | {metrics.repository_time_ms:.1f} ms |",
            f"| Context | {metrics.context_time_ms:.1f} ms |",
            f"| Tool Selection | {metrics.tool_selection_ms:.1f} ms |",
            f"| Execution (total) | {metrics.execution_time_ms:.1f} ms |",
            f"| **Total** | **{metrics.total_time_ms:.1f} ms** |",
            "",
            "## Estimated Cost",
            "",
            f"- Prompt tokens: {metrics.prompt_tokens}",
            f"- Completion tokens: {metrics.completion_tokens}",
            f"- Estimated cost: **${metrics.estimated_cost:.6f}**",
            "",
            "## Planner Summary",
            f"- Planning time: {metrics.planning_time_ms:.1f} ms",
            f"- Score: {scores.planning_score}/10 — {scores.planning_reason}",
            "",
            "## Repository Summary",
            f"- Retrieved files: {metrics.retrieved_files}",
            f"- Repository time: {metrics.repository_time_ms:.1f} ms",
            f"- Score: {scores.repository_score}/10 — {scores.repository_reason}",
            "",
            "## Context Summary",
            f"- Context tokens: {metrics.context_tokens}",
            f"- Context time: {metrics.context_time_ms:.1f} ms",
            f"- Score: {scores.context_score}/10 — {scores.context_reason}",
            "",
            "## Tool Summary",
            f"- Selected tool: {metrics.selected_tool or 'N/A'}",
            f"- Tool selection time: {metrics.tool_selection_ms:.1f} ms",
            f"- Score: {scores.tool_score}/10 — {scores.tool_reason}",
            "",
            "## Verification Summary",
            f"- Tests passed: {metrics.tests_passed}",
            f"- Score: {scores.verification_score}/10 — {scores.verification_reason}",
            "",
            "## Pipeline Scores",
            "",
            "| Stage | Score | Reason |",
            "|-------|-------|--------|",
            f"| Planning | {scores.planning_score}/10 | {scores.planning_reason} |",
            f"| Repository | {scores.repository_score}/10 | {scores.repository_reason} |",
            f"| Context | {scores.context_score}/10 | {scores.context_reason} |",
            f"| Tool | {scores.tool_score}/10 | {scores.tool_reason} |",
            f"| Verification | {scores.verification_score}/10 | {scores.verification_reason} |",
            f"| **Overall** | **{scores.overall_score}/10** | {scores.overall_reason} |",
            "",
            "## Recommendations",
            "",
            self._recommendations(metrics, scores),
        ]
        (run_dir / "report.md").write_text("\n".join(lines), encoding="utf-8")

    def _recommendations(self, metrics: EvalMetrics, scores: PipelineScores) -> str:
        recs = []
        if scores.planning_score == 0:
            recs.append("- Enable `ENABLE_PLANNER_STACK=true` to activate the PlannerStack.")
        if scores.repository_score == 0:
            recs.append("- Enable `ENABLE_REPOSITORY_INTELLIGENCE=true` for repository analysis.")
        if scores.context_score == 0:
            recs.append("- Enable `ENABLE_CONTEXT_MANAGER=true` for structured context assembly.")
        if scores.tool_score == 0:
            recs.append("- Enable `ENABLE_TOOL_ORCHESTRATOR=true` for tool policy + recovery.")
        if not metrics.success:
            recs.append("- Check the API key and model configuration in `.env`.")
        return "\n".join(recs) if recs else "All active stages performed well."

    def _write_report_html(
        self,
        result: EvalResult,
        metrics: EvalMetrics,
        scores: PipelineScores,
        events: list[dict[str, Any]],
        run_dir: Path,
    ) -> None:
        (run_dir / "report.html").write_text(
            self._build_html(result, metrics, scores, events), encoding="utf-8"
        )

    def _build_html(
        self,
        result: EvalResult,
        metrics: EvalMetrics,
        scores: PipelineScores,
        events: list[dict[str, Any]],
    ) -> str:
        status_color = "#2ecc71" if result.success else "#e74c3c"
        status_text = "SUCCESS" if result.success else "FAILED"

        events_json = _html.escape(json.dumps(events, indent=2, default=str))
        prompt_esc = _html.escape(result.prompt or "")
        response_esc = _html.escape(result.response or "")

        def score_bar(score: float) -> str:
            pct = int(score * 10)
            color = "#2ecc71" if score >= 7 else "#f39c12" if score >= 4 else "#e74c3c"
            return (
                f'<div class="bar-wrap">'
                f'<div class="bar-bg"><div class="bar" style="width:{pct}%;background:{color}"></div></div>'
                f'<span class="bar-label">{score}/10</span>'
                f"</div>"
            )

        stage_rows = "".join(
            f"<tr><td>{s}</td><td>{v:.1f} ms</td></tr>"
            for s, v in [
                ("Planning", metrics.planning_time_ms),
                ("Repository", metrics.repository_time_ms),
                ("Context", metrics.context_time_ms),
                ("Tool Selection", metrics.tool_selection_ms),
                ("Execution (total)", metrics.execution_time_ms),
            ]
        )

        score_rows = "".join(
            f"<tr><td>{s}</td><td>{score_bar(sc)}</td><td>{_html.escape(r)}</td></tr>"
            for s, sc, r in [
                ("Planning", scores.planning_score, scores.planning_reason),
                ("Repository", scores.repository_score, scores.repository_reason),
                ("Context", scores.context_score, scores.context_reason),
                ("Tool", scores.tool_score, scores.tool_reason),
                ("Verification", scores.verification_score, scores.verification_reason),
                ("Overall", scores.overall_score, scores.overall_reason),
            ]
        )

        return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Eval: {_html.escape(result.task_id)}</title>
<style>
*{{box-sizing:border-box;margin:0;padding:0}}
body{{font-family:'Courier New',monospace;background:#0d1117;color:#c9d1d9;padding:24px}}
h1,h2{{color:#58a6ff;margin-bottom:12px}}
h2{{margin-top:24px;font-size:1em;text-transform:uppercase;letter-spacing:2px}}
.card{{background:#161b22;border:1px solid #30363d;border-radius:8px;padding:16px;margin:12px 0}}
.status{{display:inline-block;padding:4px 14px;border-radius:4px;font-weight:bold;
         background:{status_color};color:#fff;font-size:0.9em}}
.run-meta{{color:#8b949e;font-size:0.85em;margin-top:6px}}
.metrics-grid{{display:flex;flex-wrap:wrap;gap:10px;margin:12px 0}}
.metric{{background:#21262d;border:1px solid #30363d;border-radius:6px;padding:12px 16px;
         min-width:120px;text-align:center}}
.metric-val{{font-size:1.4em;font-weight:bold;color:#58a6ff}}
.metric-lbl{{font-size:0.75em;color:#8b949e;margin-top:4px}}
table{{width:100%;border-collapse:collapse;font-size:0.9em}}
th,td{{padding:7px 10px;text-align:left;border-bottom:1px solid #30363d}}
th{{color:#58a6ff;font-weight:normal}}
pre{{background:#0d1117;border:1px solid #30363d;border-radius:6px;padding:14px;
     overflow:auto;max-height:380px;white-space:pre-wrap;word-break:break-word;
     font-size:0.82em;line-height:1.4}}
details{{margin:6px 0}}
summary{{cursor:pointer;color:#58a6ff;padding:4px 0;user-select:none}}
summary:hover{{text-decoration:underline}}
.bar-wrap{{display:flex;align-items:center;gap:8px}}
.bar-bg{{flex:1;max-width:120px;height:10px;background:#21262d;border-radius:5px;overflow:hidden}}
.bar{{height:100%;border-radius:5px}}
.bar-label{{font-size:0.85em;white-space:nowrap}}
</style>
</head>
<body>
<h1>Evaluation Report</h1>

<div class="card">
  <span class="status">{status_text}</span>
  <strong style="margin-left:10px">{_html.escape(result.task_id)}</strong>
  <div class="run-meta">Run ID: {_html.escape(result.run_id)}&nbsp;&nbsp;|&nbsp;&nbsp;Error: {_html.escape(result.error or 'None')}</div>
</div>

<div class="metrics-grid">
  <div class="metric"><div class="metric-val">{metrics.total_time_ms:.0f}ms</div><div class="metric-lbl">Total Time</div></div>
  <div class="metric"><div class="metric-val">{metrics.prompt_tokens}</div><div class="metric-lbl">Prompt Tokens</div></div>
  <div class="metric"><div class="metric-val">{metrics.completion_tokens}</div><div class="metric-lbl">Completion Tokens</div></div>
  <div class="metric"><div class="metric-val">${metrics.estimated_cost:.4f}</div><div class="metric-lbl">Est. Cost</div></div>
  <div class="metric"><div class="metric-val">{scores.overall_score}/10</div><div class="metric-lbl">Overall Score</div></div>
  <div class="metric"><div class="metric-val">{metrics.retrieved_files}</div><div class="metric-lbl">Files Retrieved</div></div>
</div>

<div class="card">
  <h2>Pipeline Timeline</h2>
  <table>
  <tr><th>Stage</th><th>Duration</th></tr>
  {stage_rows}
  <tr><th>Total</th><th>{metrics.total_time_ms:.1f} ms</th></tr>
  </table>
</div>

<div class="card">
  <h2>Pipeline Scores</h2>
  <table>
  <tr><th>Stage</th><th>Score</th><th>Reason</th></tr>
  {score_rows}
  </table>
</div>

<div class="card">
  <h2>Prompt</h2>
  <pre>{prompt_esc}</pre>
</div>

<div class="card">
  <h2>Response</h2>
  <pre>{response_esc}</pre>
</div>

<div class="card">
  <details>
    <summary>Events ({len(events)} captured) ▾</summary>
    <pre style="margin-top:8px">{events_json}</pre>
  </details>
</div>

</body>
</html>"""

    # ── summary.json ───────────────────────────────────────────────────────────

    def update_summary(
        self,
        runs_dir: Path,
        metrics: EvalMetrics,
        scores: PipelineScores,
        result: EvalResult,
        pricing: Any,
    ) -> EvalSummary:
        """Incrementally update runs/summary.json and return the new EvalSummary."""
        summary_path = runs_dir / "summary.json"
        existing: dict[str, Any] = {}
        if summary_path.exists():
            try:
                existing = json.loads(summary_path.read_text(encoding="utf-8"))
            except Exception:
                existing = {}

        runs = int(existing.get("runs", 0)) + 1
        successful = int(existing.get("successful", 0)) + (1 if result.success else 0)
        failed = int(existing.get("failed", 0)) + (0 if result.success else 1)
        total_cost = float(existing.get("total_estimated_cost", 0.0)) + metrics.estimated_cost
        prev = runs - 1

        def _avg(key: str, new_val: float) -> float:
            return (float(existing.get(key, 0.0)) * prev + new_val) / runs

        # V2.1 scores are averaged only over runs where all pipeline stages were active
        # (planning_score > 0 indicates V2.1 was wired in for that run)
        v21_active = scores.planning_score > 0
        v21_runs = int(existing.get("v21_runs", 0)) + (1 if v21_active else 0)
        v21_prev = v21_runs - (1 if v21_active else 0)

        def _v21_avg(key: str, new_val: float) -> float:
            if v21_runs == 0:
                return 0.0
            if not v21_active:
                return float(existing.get(key, 0.0))
            return (float(existing.get(key, 0.0)) * v21_prev + new_val) / v21_runs

        summary = EvalSummary(
            runs=runs,
            successful=successful,
            failed=failed,
            success_rate=round(successful / runs, 4),
            average_runtime_ms=round(_avg("average_runtime_ms", metrics.total_time_ms), 2),
            average_prompt_tokens=round(_avg("average_prompt_tokens", metrics.prompt_tokens), 2),
            average_completion_tokens=round(
                _avg("average_completion_tokens", metrics.completion_tokens), 2
            ),
            total_estimated_cost=round(total_cost, 6),
            remaining_budget=round(pricing.remaining_budget(), 4),
            v21_active_since=existing.get("v21_active_since", ""),
            v21_runs=v21_runs,
            planner_score=round(_v21_avg("planner_score", scores.planning_score), 2),
            repository_score=round(_v21_avg("repository_score", scores.repository_score), 2),
            context_score=round(_v21_avg("context_score", scores.context_score), 2),
            tool_score=round(_v21_avg("tool_score", scores.tool_score), 2),
            verification_score=round(_v21_avg("verification_score", scores.verification_score), 2),
        )
        runs_dir.mkdir(parents=True, exist_ok=True)
        summary_path.write_text(
            json.dumps(summary.model_dump(), indent=2), encoding="utf-8"
        )
        return summary

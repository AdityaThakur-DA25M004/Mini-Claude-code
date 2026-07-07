"""Benchmark reporting — JSON, Markdown, HTML dashboard, and CSV.

All four artifacts are written from a single :class:`BenchmarkReport`:

* ``benchmark.json`` — the full serialized report (source of truth, replayable).
* ``benchmark.md``   — a human-readable mode-comparison summary.
* ``benchmark.html`` — a self-contained dashboard (inline CSS/JS, no external
  deps) with a mode-comparison table, per-metric bars, and — when history is
  supplied — sparkline trends.
* ``benchmark.csv``  — one row per (task, mode), every metric flat, for
  spreadsheets and downstream analysis.

The comparison always highlights each mode's delta versus the baseline so the
contribution of each subsystem is legible at a glance.
"""

from __future__ import annotations

import csv
import html as _html
import io
import json
from pathlib import Path

from benchmark.models import BenchmarkReport, ModeAggregate, TrendSeries

# Metrics where a *lower* value is better (used to colour deltas correctly).
LOWER_IS_BETTER = {
    "latency_ms", "prompt_tokens", "completion_tokens", "total_tokens",
    "estimated_cost", "tool_calls", "duplicate_tool_calls", "iterations",
    "planner_revisions", "review_iterations", "review_findings",
    "verification_failures", "retrieval_count",
}
# Note: reused_evidence is deliberately *not* here — re-reading already-seen
# files is evidence reuse (a caching benefit), not waste, so it is not penalised.

# Headline metrics surfaced in the compact comparison table (in order).
HEADLINE = [
    "task_success", "correctness", "task_completion", "latency_ms",
    "total_tokens", "tool_calls", "duplicate_tool_calls",
    "confidence_calibration", "evidence_quality", "repository_coverage",
    "review_findings", "verification_failures",
]


def write_reports(
    report: BenchmarkReport,
    out_dir: Path,
    *,
    trends: list[TrendSeries] | None = None,
) -> dict[str, Path]:
    """Write all four artifacts into *out_dir*; return a name→path map."""
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = {
        "json": out_dir / "benchmark.json",
        "md": out_dir / "benchmark.md",
        "html": out_dir / "benchmark.html",
        "csv": out_dir / "benchmark.csv",
    }
    paths["json"].write_text(to_json(report), encoding="utf-8")
    paths["md"].write_text(to_markdown(report), encoding="utf-8")
    paths["html"].write_text(to_html(report, trends=trends), encoding="utf-8")
    paths["csv"].write_text(to_csv(report), encoding="utf-8")
    return paths


# ── JSON ─────────────────────────────────────────────────────────────────────────


def to_json(report: BenchmarkReport) -> str:
    return json.dumps(report.model_dump(), indent=2, default=str)


# ── CSV ──────────────────────────────────────────────────────────────────────────


def to_csv(report: BenchmarkReport) -> str:
    buf = io.StringIO()
    fields = ["task_id", "task_category", "mode", "run_id", "success", "error"]
    metric_fields = _metric_fields(report)
    writer = csv.writer(buf)
    writer.writerow([*fields, *metric_fields])
    for r in report.results:
        m = r.metrics.to_dict()
        writer.writerow(
            [r.task_id, r.task_category, r.mode, r.run_id, r.success, r.error]
            + [("" if m.get(f) is None else m.get(f)) for f in metric_fields]
        )
    return buf.getvalue()


def _metric_fields(report: BenchmarkReport) -> list[str]:
    from benchmark.models import BenchmarkMetrics

    return BenchmarkMetrics.numeric_fields()


# ── Markdown ─────────────────────────────────────────────────────────────────────


def _fmt(metric: str, value: float | None) -> str:
    if value is None:
        return "n/a"
    if metric in ("task_success",):
        return f"{value * 100:.0f}%"
    if metric in ("latency_ms",):
        return f"{value:.0f}ms"
    if metric in ("total_tokens", "prompt_tokens", "completion_tokens", "tool_calls",
                  "duplicate_tool_calls", "iterations", "planner_revisions",
                  "review_iterations", "review_findings", "verification_failures",
                  "explored_files", "explored_symbols", "reused_evidence",
                  "retrieval_count"):
        return f"{value:.1f}"
    if metric in ("estimated_cost",):
        return f"${value:.4f}"
    return f"{value:.2f}"


def to_markdown(report: BenchmarkReport) -> str:
    lines: list[str] = [
        "# Benchmark Report",
        "",
        f"**Benchmark ID:** `{report.benchmark_id}`  ",
        f"**Suite:** `{report.suite or 'ad-hoc'}`  ",
        f"**Modes:** {', '.join(report.modes)}  ",
        f"**Tasks:** {len(report.task_ids)}  ",
        f"**Baseline:** `{report.baseline_mode}`",
        "",
        "## Mode comparison (means across tasks)",
        "",
    ]
    header = "| Metric | " + " | ".join(report.modes) + " |"
    sep = "|" + "---|" * (len(report.modes) + 1)
    lines += [header, sep]
    agg_by_mode = {a.mode: a for a in report.aggregates}
    for metric in HEADLINE:
        row = [f"| {metric} "]
        for mode in report.modes:
            agg = agg_by_mode.get(mode)
            val = agg.means.get(metric) if agg else None
            cell = _fmt(metric, val)
            if agg and mode != report.baseline_mode and val is not None:
                delta = agg.deltas_vs_baseline.get(metric)
                if delta is not None and abs(delta) >= 1e-9:
                    arrow = _delta_arrow(metric, delta)
                    cell += f" {arrow}"
            row.append(f"| {cell} ")
        lines.append("".join(row) + "|")

    lines += ["", "## Success rate", "", "| Mode | Success rate | Runs |", "|---|---|---|"]
    for a in report.aggregates:
        lines.append(f"| {a.mode} | {a.success_rate * 100:.0f}% | {a.runs} |")

    lines += ["", "## Deltas vs baseline", ""]
    lines.append(_delta_summary(report))
    lines.append("")
    return "\n".join(lines)


def _delta_arrow(metric: str, delta: float) -> str:
    lower_better = metric in LOWER_IS_BETTER
    improved = (delta < 0) if lower_better else (delta > 0)
    sign = "+" if delta > 0 else ""
    mark = "✅" if improved else "⚠️"
    return f"({sign}{_fmt(metric, delta) if metric != 'task_success' else f'{delta*100:+.0f}%'} {mark})"


def _delta_summary(report: BenchmarkReport) -> str:
    parts: list[str] = []
    for a in report.aggregates:
        if a.mode == report.baseline_mode or not a.deltas_vs_baseline:
            continue
        improved = _notable(a, improved=True)
        regressed = _notable(a, improved=False)
        parts.append(f"**{a.mode}** — improved: {improved or 'none'}; regressed: {regressed or 'none'}")
    return "\n\n".join(parts) if parts else "_(baseline only)_"


def _notable(agg: ModeAggregate, *, improved: bool) -> str:
    out = []
    for metric, delta in agg.deltas_vs_baseline.items():
        if abs(delta) < 1e-6:
            continue
        lower_better = metric in LOWER_IS_BETTER
        is_improved = (delta < 0) if lower_better else (delta > 0)
        if is_improved == improved:
            out.append(f"{metric} ({'+' if delta > 0 else ''}{delta:g})")
    return ", ".join(out[:6])


# ── HTML dashboard ───────────────────────────────────────────────────────────────


def to_html(report: BenchmarkReport, *, trends: list[TrendSeries] | None = None) -> str:
    modes = report.modes
    agg_by_mode = {a.mode: a for a in report.aggregates}

    def cell(mode: str, metric: str) -> str:
        agg = agg_by_mode.get(mode)
        val = agg.means.get(metric) if agg else None
        txt = _html.escape(_fmt(metric, val))
        if agg and mode != report.baseline_mode and val is not None:
            delta = agg.deltas_vs_baseline.get(metric)
            if delta is not None and abs(delta) >= 1e-9:
                lower_better = metric in LOWER_IS_BETTER
                improved = (delta < 0) if lower_better else (delta > 0)
                color = "#2ecc71" if improved else "#e74c3c"
                sign = "+" if delta > 0 else ""
                txt += (
                    f'<span class="delta" style="color:{color}">'
                    f'{sign}{_html.escape(_fmt(metric, delta))}</span>'
                )
        return f"<td>{txt}</td>"

    header = "".join(f"<th>{_html.escape(m)}</th>" for m in modes)
    rows = ""
    for metric in HEADLINE:
        cells = "".join(cell(m, metric) for m in modes)
        rows += f"<tr><td class='metric'>{_html.escape(metric)}</td>{cells}</tr>"

    success_cards = "".join(
        f'<div class="metric"><div class="metric-val">{a.success_rate * 100:.0f}%</div>'
        f'<div class="metric-lbl">{_html.escape(a.mode)}</div></div>'
        for a in report.aggregates
    )

    trend_html = _trend_html(trends) if trends else ""
    data_json = _html.escape(json.dumps(report.model_dump(), default=str))

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Benchmark: {_html.escape(report.suite or report.benchmark_id)}</title>
<style>
*{{box-sizing:border-box;margin:0;padding:0}}
body{{font-family:'Segoe UI',system-ui,sans-serif;background:#0d1117;color:#c9d1d9;padding:24px;max-width:1200px;margin:0 auto}}
h1{{color:#58a6ff;margin-bottom:4px}}
h2{{color:#58a6ff;margin:24px 0 12px;font-size:0.95em;text-transform:uppercase;letter-spacing:2px}}
.sub{{color:#8b949e;font-size:0.85em;margin-bottom:8px}}
.card{{background:#161b22;border:1px solid #30363d;border-radius:8px;padding:16px;margin:12px 0;overflow-x:auto}}
.metrics-grid{{display:flex;flex-wrap:wrap;gap:10px}}
.metric{{background:#21262d;border:1px solid #30363d;border-radius:6px;padding:12px 16px;min-width:120px;text-align:center}}
.metric-val{{font-size:1.5em;font-weight:bold;color:#58a6ff}}
.metric-lbl{{font-size:0.75em;color:#8b949e;margin-top:4px}}
table{{width:100%;border-collapse:collapse;font-size:0.9em}}
th,td{{padding:8px 12px;text-align:right;border-bottom:1px solid #30363d;white-space:nowrap}}
th:first-child,td.metric{{text-align:left}}
th{{color:#58a6ff;font-weight:600;position:sticky;top:0;background:#161b22}}
td.metric{{color:#c9d1d9;font-weight:600}}
.delta{{display:inline-block;margin-left:6px;font-size:0.8em;font-weight:600}}
.spark{{display:inline-block;vertical-align:middle}}
.trend-row{{display:flex;align-items:center;gap:12px;padding:6px 0;border-bottom:1px solid #21262d;font-size:0.85em}}
.trend-label{{width:280px;color:#8b949e}}
code{{color:#79c0ff}}
</style>
</head>
<body>
<h1>Benchmark Dashboard</h1>
<div class="sub">ID <code>{_html.escape(report.benchmark_id)}</code> · suite <code>{_html.escape(report.suite or 'ad-hoc')}</code> · {len(report.task_ids)} task(s) · baseline <code>{_html.escape(report.baseline_mode)}</code></div>

<h2>Success rate by mode</h2>
<div class="card"><div class="metrics-grid">{success_cards}</div></div>

<h2>Mode comparison (mean per metric · Δ vs baseline)</h2>
<div class="card">
<table>
<thead><tr><th>Metric</th>{header}</tr></thead>
<tbody>{rows}</tbody>
</table>
</div>
{trend_html}
<details style="margin-top:16px">
<summary style="cursor:pointer;color:#58a6ff">Raw report JSON ▾</summary>
<pre style="background:#0d1117;border:1px solid #30363d;border-radius:6px;padding:14px;overflow:auto;max-height:400px;white-space:pre-wrap;font-size:0.78em">{data_json}</pre>
</details>
</body>
</html>"""


def _trend_html(trends: list[TrendSeries]) -> str:
    rows = ""
    for s in trends:
        if len(s.points) < 2:
            continue
        rows += (
            f'<div class="trend-row"><span class="trend-label">'
            f'{_html.escape(s.mode)} · {_html.escape(s.metric)}</span>'
            f'{_sparkline([p.value for p in s.points])}'
            f'<span style="color:#8b949e">{s.points[-1].value:g}</span></div>'
        )
    if not rows:
        return ""
    return f'<h2>Historical trends</h2><div class="card">{rows}</div>'


def _sparkline(values: list[float], width: int = 160, height: int = 28) -> str:
    """Inline SVG sparkline — no external deps, renders anywhere."""
    if not values:
        return ""
    lo, hi = min(values), max(values)
    span = (hi - lo) or 1.0
    n = len(values)
    step = width / max(1, n - 1)
    pts = " ".join(
        f"{i * step:.1f},{height - ((v - lo) / span) * height:.1f}"
        for i, v in enumerate(values)
    )
    return (
        f'<svg class="spark" width="{width}" height="{height}">'
        f'<polyline fill="none" stroke="#58a6ff" stroke-width="1.5" points="{pts}"/></svg>'
    )

"""Benchmark CLI.

Examples::

    # list what's available
    python -m benchmark --list-modes
    python -m benchmark --list-suites

    # run a suite across all modes, write reports + save to history
    python -m benchmark --suite core --out runs/benchmarks/latest

    # ad-hoc: pick tasks and modes explicitly
    python -m benchmark --tasks fix_divide_zero,rename_auth_service \
        --modes baseline,full_pipeline

    # regression-gate the latest run against the saved baseline (exit 1 on regress)
    python -m benchmark --suite core --regression

    # promote the run just produced to be the new baseline
    python -m benchmark --suite core --promote-baseline

    # render trends from stored history into the HTML dashboard
    python -m benchmark --suite core --trends
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime
from pathlib import Path

from benchmark.history import DEFAULT_HISTORY_DIR, HistoryStore, build_trends, check_regressions
from benchmark.modes import list_modes
from benchmark.report import write_reports
from benchmark.runner import BenchmarkRunner
from benchmark.suite import ad_hoc_suite, list_suites, load_suite


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m benchmark", description="Agent execution-mode benchmark framework")
    p.add_argument("--suite", help="Named suite to run (see --list-suites)")
    p.add_argument("--tasks", help="Comma-separated task ids (ad-hoc suite)")
    p.add_argument("--categories", help="Comma-separated task categories (ad-hoc suite)")
    p.add_argument("--modes", help="Comma-separated mode names, or 'all' (default: all)")
    p.add_argument("--out", help="Output directory for reports (default: runs/benchmarks/<stamp>)")
    p.add_argument("--history-dir", default=str(DEFAULT_HISTORY_DIR), help="History store directory")
    p.add_argument("--no-history", action="store_true", help="Do not save this run to history")
    p.add_argument("--regression", action="store_true", help="Check against saved baseline; exit 1 on regression")
    p.add_argument("--promote-baseline", action="store_true", help="Save this run as the regression baseline")
    p.add_argument("--trends", action="store_true", help="Render historical trends into the HTML dashboard")
    p.add_argument("--list-modes", action="store_true", help="List execution modes and exit")
    p.add_argument("--list-suites", action="store_true", help="List benchmark suites and exit")
    return p


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)

    if args.list_modes:
        for m in list_modes():
            flags = ", ".join(m.enabled_flags()) or "(none)"
            print(f"{m.name:20} {m.description}\n{'':20} flags: {flags}")
        return 0

    if args.list_suites:
        for name in list_suites():
            print(name)
        return 0

    # Resolve the suite (named or ad-hoc).
    if args.suite:
        suite = load_suite(args.suite)
    elif args.tasks or args.categories:
        suite = ad_hoc_suite(
            _split(args.tasks), _split(args.categories), _split(args.modes)
        )
    else:
        print("Error: pass --suite, or --tasks/--categories (see --help).", file=sys.stderr)
        return 2

    if args.modes and not (args.tasks or args.categories):
        # Named suite + explicit modes override.
        suite.modes = _split(args.modes) or []

    tasks = suite.resolve_tasks()
    modes = suite.resolve_modes()
    if not tasks:
        print("Error: suite resolved to zero tasks.", file=sys.stderr)
        return 1

    print(f"Benchmarking {len(tasks)} task(s) × {len(modes)} mode(s): "
          f"{', '.join(m.name for m in modes)}")

    runner = BenchmarkRunner()
    report = runner.run(tasks, modes, suite=suite.name)

    history = HistoryStore(Path(args.history_dir))
    if not args.no_history:
        history.save(report)
    if args.promote_baseline:
        history.promote_baseline(report)
        print(f"Promoted {report.benchmark_id} to baseline.")

    trends = None
    if args.trends:
        trends = build_trends(history.load_all(), modes=[m.name for m in modes])

    out_dir = Path(args.out) if args.out else DEFAULT_HISTORY_DIR / datetime.now().strftime("%Y%m%d_%H%M%S")
    paths = write_reports(report, out_dir, trends=trends)
    print(f"Reports written to {out_dir}:")
    for kind, path in paths.items():
        print(f"  {kind:5} {path}")

    exit_code = 0
    if args.regression:
        baseline = history.baseline()
        if baseline is None:
            print("No baseline found — run with --promote-baseline first.", file=sys.stderr)
        else:
            reg = check_regressions(report, baseline)
            print(f"\nRegression check vs {baseline.benchmark_id}: "
                  f"{'PASS' if reg.passed else 'FAIL'} "
                  f"({len(reg.regressed)} regressed, {len(reg.improved)} improved)")
            for f in reg.regressed:
                print(f"  [REGRESS] {f.mode}/{f.metric}: {f.baseline_value} -> {f.current_value} (Δ{f.delta:+g})")
            (out_dir / "regression.json").write_text(reg.model_dump_json(indent=2), encoding="utf-8")
            if not reg.passed:
                exit_code = 1

    print(f"\nSummary: {report.benchmark_id}")

    def _num(mean: object) -> float:
        # A metric key can be present but None (e.g. correctness for an ungraded
        # task); coerce to 0.0 so the summary line never crashes on format.
        return float(mean) if isinstance(mean, int | float) else 0.0

    for a in report.aggregates:
        print(f"  {a.mode:20} success={a.success_rate * 100:.0f}%  "
              f"correctness={_num(a.means.get('correctness')):.2f}  "
              f"latency={_num(a.means.get('latency_ms')):.0f}ms  "
              f"tokens={_num(a.means.get('total_tokens')):.0f}")
    return exit_code


def _split(value: str | None) -> list[str] | None:
    if not value:
        return None
    return [v.strip() for v in value.split(",") if v.strip()]


if __name__ == "__main__":
    sys.exit(main())

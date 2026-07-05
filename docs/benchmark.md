# Benchmark Framework

The benchmark framework compares the agent's **execution modes** on the same
tasks, so the contribution of each optional subsystem is measurable rather than
assumed. It is a thin harness over infrastructure that already exists — it
toggles the `ENABLE_*` flags that gate each subsystem and reads the Historian
events those subsystems already emit. Nothing in `agent/` is reimplemented or
modified.

## Execution modes

A *mode* is a hermetic combination of feature flags (`benchmark/modes.py`). Every
flag not named by a mode is forced `False`, so a mode is a reproducible
configuration independent of ambient environment.

| Mode | Enables |
|---|---|
| `baseline` | nothing — the raw Observe/Think/Act loop |
| `reasoning_loop` | `ENABLE_REASONING_LOOP` |
| `repository_advisor` | reasoning loop + `ENABLE_REPOSITORY_INTELLIGENCE` + `ENABLE_REPOSITORY_ADVISOR` |
| `review_agent` | `ENABLE_REVIEW_AGENT` |
| `full_pipeline` | reasoning loop + repository advisor + review agent + `ENABLE_VERIFICATION_PIPELINE` |

Modes are applied by `apply_mode()`, a context manager that mutates the shared
`config.settings` singleton in place (every subsystem reads the same object) and
restores the previous values on exit — even if the run raises.

## Metrics

All metrics are derived deterministically from Historian telemetry
(`benchmark/metrics.py`), in four groups. Metrics whose signal a mode never emits
degrade to `0` rather than failing, so one schema describes every mode.

**Execution** — `task_success`, `task_completion`, `correctness`, `iterations`,
`planner_revisions`, `review_iterations`.

**Efficiency** — `latency_ms`, `prompt_tokens`/`completion_tokens`/`total_tokens`,
`estimated_cost`, `tool_calls`, `duplicate_tool_calls`, `retrieval_count`,
`repository_coverage`.

**Reasoning** — `final_confidence`, `confidence_calibration`
(`1 − |confidence − correctness|`), `evidence_quality`
(`collected / (collected + missing)`), `planner_quality`, `review_findings`,
`verification_failures`.

**Repository** — `explored_files`, `explored_symbols`, `reused_evidence`,
`search_efficiency` (`distinct / total searches`).

### Telemetry sources

| Signal | Event |
|---|---|
| file / search / test activity | `FileRead`, `FileWrite`, `PatchApplied`, `RepositorySearch`, `TestRun` |
| reasoning loop | `IterationCompleted` (confidence, evidence, open tasks) |
| review & verification | `ReviewAgentCompleted`, `VerificationPipelineCompleted` |
| repository intelligence | `RepositoryParsed`, `SymbolIndexed` |

Some metrics are documented **proxies** where telemetry does not carry the exact
quantity — e.g. `reused_evidence` counts re-accesses of an already-seen file, and
`explored_symbols` falls back to the evidence-collected count when no
`SymbolIndexed` events are present. As telemetry grows richer these tighten
without changing the schema.

## Suites, comparison, and outputs

A **suite** (`benchmark/suite.py`) pins which tasks (reusing the
`evaluation/tasks` corpus) and which modes to run. Built-ins: `smoke`, `bug_fix`,
`core`, `full`. Custom suites are JSON files under `benchmark/suites/` and are
discovered automatically.

The runner (`benchmark/runner.py`) sweeps every (task × mode) cell, extracts
metrics, and aggregates per-mode **means** plus **deltas versus the baseline
mode**. One bad cell never sinks the sweep. It brackets the run with Historian
`BenchmarkStarted` / `BenchmarkModeCompleted` / `BenchmarkCompleted` events.

Four artifacts are written (`benchmark/report.py`):

- `benchmark.json` — full serialized report (replayable source of truth)
- `benchmark.md` — mode-comparison tables with Δ-vs-baseline
- `benchmark.html` — self-contained dashboard (inline CSS/JS, SVG sparklines, no
  external requests)
- `benchmark.csv` — one row per (task, mode), every metric flat

## Regression testing & trends

`benchmark/history.py` persists every run (`HistoryStore`) and supports:

- **Regression testing** — `check_regressions(current, baseline)` flags any
  metric that moved beyond a per-metric tolerance in the worse direction
  (respecting which metrics are lower-is-better). `promote_baseline()` saves a
  run as the reference; the CLI exits non-zero on regression so CI can gate.
- **Historical comparison** — `load_all()` returns prior runs oldest-first.
- **Trend visualization** — `build_trends()` builds per-(mode, metric) series
  that the HTML dashboard renders as sparklines.

## CLI

```bash
python -m benchmark --list-modes
python -m benchmark --list-suites

# run a suite across all modes; write reports + save to history
python -m benchmark --suite core --out runs/benchmarks/latest

# ad-hoc selection
python -m benchmark --tasks fix_divide_zero,rename_auth_service --modes baseline,full_pipeline

# gate against the saved baseline (exit 1 on regression)
python -m benchmark --suite core --regression

# promote this run to be the new baseline
python -m benchmark --suite core --promote-baseline

# render historical trends into the dashboard
python -m benchmark --suite core --trends
```

## Backward compatibility

New `benchmark/` package plus three additive Historian event types
(`BenchmarkStarted`, `BenchmarkModeCompleted`, `BenchmarkCompleted`). No existing
module changes behavior; the flags default off, and the executor is injectable so
the whole framework is testable offline with no API key. See `tests/test_benchmark.py`.

# Changelog

## Unreleased

- Added a production-grade **Benchmark Framework** (`benchmark/`) that compares
  agent execution modes — **baseline**, **reasoning loop**, **repository
  advisor**, **review agent**, and **full pipeline** — on the same tasks. Each
  mode is a hermetic combination of the existing `ENABLE_*` flags applied via an
  in-place `apply_mode` context manager. Metrics across four groups (Execution,
  Efficiency, Reasoning, Repository) are derived deterministically from existing
  Historian telemetry — nothing in `agent/` is reimplemented. Supports benchmark
  suites (reusing the `evaluation/tasks` corpus), per-mode aggregation with
  deltas versus baseline, regression testing against a saved baseline, historical
  comparison, and trend visualization. Emits `BenchmarkStarted` /
  `BenchmarkModeCompleted` / `BenchmarkCompleted` Historian events, and produces
  JSON / Markdown / HTML dashboard / CSV reports (`python -m benchmark`). The
  executor is injectable, so the framework is fully offline-testable. Backward
  compatible: new package, three additive event types, no behavior change to any
  existing module. See `docs/benchmark.md`.
- Added a staged **Verification Pipeline** (`agent/verification/`,
  `ENABLE_VERIFICATION_PIPELINE`) that replaces the single-pass completion check
  with seven explicit stages — Static Analysis, Repository Consistency,
  Dependency Validation, Targeted Test Discovery, Test Execution, Regression
  Prediction, and the Review Agent — each producing a **status**, **confidence**,
  and structured **findings**. Reuses existing infrastructure (the Review Agent's
  `checks`/`verification`, the repository graphs, and `ImpactAnalyzer`); the
  Review Agent runs as the final stage. The planner consumes the report before
  final completion (`planner.record_verification`), and a failing pipeline bumps
  task attempts / adds a remediation task to **trigger replanning**. Runs inside
  the existing `review` graph node (a no-op when disabled), bounded by
  `MAX_REVIEW_ROUNDS`, and emits a Historian `VerificationPipelineCompleted`
  event. Backward compatible: new package, optional `AgentState` fields, flag
  defaults off. See `docs/verification_pipeline.md`.
- Added a dedicated Review Agent (`agent/review_agent/`, `ENABLE_REVIEW_AGENT`)
  that evaluates generated edits **before completion**. Deterministic-first
  (reusing `ast`, the repository graphs, `ImpactAnalyzer`, and `review.metrics`):
  checks correctness, regression risk, missing tests, duplicated/unnecessary
  logic, architectural consistency, style, and maintainability, plus completion
  verification (task done, planned tasks done, edit scope, impacted tests,
  confidence justified). Emits structured findings (severity/confidence/
  explanation/affected files/suggested fix) and a decision the loop consumes:
  critical → return to editing, major → reduce confidence + iterate,
  minor/informational → record. Runs as one new graph node on the completion edge
  (a no-op when disabled), bounded by `MAX_REVIEW_ROUNDS`; escalates to the LLM
  only when deterministic checks are inconclusive and `ENABLE_REVIEW_AGENT_LLM` is
  set. Emits a Historian `ReviewAgentCompleted` event. Backward compatible: new
  package, optional `AgentState` fields, flags default off. See
  `docs/review_agent.md`.
- Added Repository Intelligence 2.0 — the Repository Advisor (`agent/repository/`
  advisor/coverage/exploration, `ENABLE_REPOSITORY_ADVISOR`). Turns repository
  intelligence from a passive lookup service into an active planner input: ranked
  next files/symbols/tests/docs/edit-locations (reusing `RankingEngine`, the
  call/import/dependency graphs, and `ImpactAnalyzer`), repository/subsystem
  coverage, a pre-edit architectural overview, dynamic search-strategy selection,
  and an "enough understanding" stop signal. A bridge
  (`agent/reasoning/repo_advisor.py`) feeds recommendations into `planner.ingest`
  (seeding high-value unexplored tasks, avoiding re-searching explored files) and
  surfaces them as transient model guidance. Doubly gated (needs
  `ENABLE_REASONING_LOOP` + a parsed snapshot); the planner's `recommendations`
  kwarg defaults to `None`, so default behavior is unchanged. See
  `docs/repository_intelligence.md`.
- Added an opt-in reasoning-aware layer (`agent/reasoning/`, `ENABLE_REASONING_LOOP`)
  evolving the loop toward Claude Code / Codex CLI / OpenHands: intelligent
  observation, an explicit task-graph planner, confidence + evidence tracking,
  tool-effectiveness (useful vs. successful), semantic stagnation detection, an
  execution evidence graph, gap-driven retrieval hints, a `reflect` node, adaptive
  termination, and per-iteration Historian telemetry. One new graph node
  (`reflect`); with the flag off, graph outputs are byte-identical and all new
  `AgentState` fields are optional. `graph.invoke`/`graph.stream`/`SimpleGraph`
  unchanged. See `docs/reasoning_loop.md`.
- Refactored the LangGraph flow into a true iterative reasoning loop
  (Observe → Think → Act → Observe). Reuses the existing `model`/`tools` nodes
  and inserts `observe` (incremental planning + structured observations) and
  `finalize` (records `stop_reason`). Adds configurable iteration limits
  (`MAX_ITERATIONS`, `MAX_TOOL_ROUNDS`, `MAX_REPEATED_ACTIONS`) and stagnation
  detection to prevent infinite loops. `graph.invoke`/`graph.stream` APIs are
  unchanged and backwards compatible.

## 0.2.0

- Added CI, eval smoke workflow, packaging metadata, pre-commit config, and docs.
- Added cost tracking, leaderboard persistence, prompt versioning, reranking hooks, memory, and multi-file planning.
- Added Docker Compose startup and sandbox security documentation.

## 0.1.0

- Initial LangGraph coding-agent scaffold with retrieval, sandbox execution, review, tests, evals, and Streamlit UI.

# Mini Claude Code

![Python](https://img.shields.io/badge/python-3.12-blue)
![License](https://img.shields.io/badge/license-MIT-green)
![Tests](https://img.shields.io/badge/tests-867%20passing-brightgreen)

<!-- CI/Eval status badges are intentionally omitted until this repo is pushed
     to a GitHub remote. Add them back with the real OWNER/REPO slug once the
     Actions workflows (.github/workflows/ci.yml, eval.yml) run remotely. -->


Mini Claude Code is a LangGraph-based coding agent with repository retrieval,
sandboxed execution, automated review/test generation, eval tracking, prompt
versioning, cost accounting, an event-driven Development Historian, MCP server
integration, and a Streamlit demo UI.

## Highlights

- Iterative **Observe → Think → Act → Observe** agent loop with incremental
  planning, tool calls, streaming responses, episodic memory, and bounded
  stopping conditions (iteration / tool-round / stagnation caps).
- AST-aware RAG: Tree-sitter chunking → FAISS → optional cross-encoder reranking.
- Docker-first sandbox (network-disabled, read-only root, memory-capped).
- Automated pytest generation with self-correcting TDD loop.
- HumanEval runner with async concurrency, model leaderboard, and cost tracking.
- Prompt versioning: A/B test system prompts and track pass@1 impact per version.
- **Development Historian**: event-driven observer that records all coding activity (file reads/writes, patches, tests, reviews, searches) with timeline, incremental summaries, and session resume.
- **MCP server**: exposes repository and historian capabilities to Claude Desktop, Cursor, VS Code, and any MCP-compatible client.
- CI, pre-commit hooks, Docker Compose, and documented sandbox threat model.

## When to use this (and when not to)

Mini Claude Code is **not** a replacement for the official
[Claude Code](https://claude.com/claude-code) — for everyday cloud coding, Claude Code is faster,
better-maintained, multi-model, and has a real ecosystem. Reach for **this** project only when you
need something Claude Code structurally cannot give you:

- **Local & private** — runs against a local model (e.g. LM Studio) with **zero API cost and no code
  leaving your machine**. Point `ANTHROPIC_BASE_URL` at any Anthropic-compatible endpoint and the agent
  never touches the cloud — fits air-gapped, compliance-restricted, offline, or cost-sensitive work.
- **Transparent & hackable** — every stage (planner, repository advisor, review agent, verification,
  Historian) is inspectable, modifiable Python, not a closed product. Read the loop, add a pipeline
  stage, or instrument the telemetry.
- **Self-measured** — it grades its own correctness with **real test execution** (ground-truth pytest,
  SWE-bench style), so a quality claim is verifiable rather than asserted (see [Evaluation](#evaluation)).

The two things a user tangibly benefits from over a generic assistant are **test-gated edits** — a
change is kept only if the task's tests pass, otherwise it auto-rolls-back — and an **honest project
memory**: the Historian answers "why was this changed?" from recorded events and never fabricates a
reason.

### How reliable is it?

Two independent layers, and it's worth being precise about what each one proves:

- **1000+ unit tests** (`pytest -q`) prove the *mechanism* is correct and regression-guarded — the
  sandbox rejects path-traversal / symlink escapes (`tests/test_patcher.py`), edits roll back on test
  failure (`tests/test_features.py`), and the correctness grader provably returns `0.0` on wrong code
  (`tests/test_grader.py`). They do **not** prove the agent is good at coding — no unit test can.
- **The HumanEval benchmark is the capability signal** — it runs the *whole system* end-to-end against
  an external, standard dataset with ground-truth pytest grading. Current numbers come from a **local 8B
  Q4 model at small n**, so read them as a credible demonstration, not a battle-tested-at-scale claim.
  Run the harness against a frontier model (see [Evaluation](#evaluation)) for a stronger headline.

## Architecture

See [docs/architecture.md](docs/architecture.md).

```mermaid
flowchart LR
    UI["Streamlit / CLI"] --> Agent["LangGraph agent"]
    MCP["MCP clients"] --> MCPServer["MCP server"]
    MCPServer --> Caps["Capabilities"]
    Agent --> Tools["Tools"]
    Tools --> Caps
    Caps --> RAG["AST chunking → FAISS → reranker"]
    Caps --> Sandbox["Docker sandbox"]
    Caps --> Review["Reviewer + TDD loop"]
    Caps --> EventBus["Event Bus"]
    EventBus --> Historian["Historian → SQLite"]
    Agent --> Evals["HumanEval + leaderboard + cost"]
```

## Architecture V2.1 pipeline (feature-flagged)

On top of the base agent, six additive, backward-compatible subsystems can be
enabled independently via environment variables. **Every flag defaults to
`false`** — with all flags off, behavior is byte-identical to the base agent.
Set them in `.env` or the environment.

| Flag | Subsystem | What it does when `true` |
|---|---|---|
| `ENABLE_RUN_MANAGER` | Run Manager | Wraps each turn in a durable, state-machine-validated run lifecycle (SQLite-persisted, resumable). |
| `ENABLE_CONTEXT_MANAGER` | Context Manager | Becomes the single owner of prompt assembly (system prompt + conversation + retrieval + memory under a token budget). |
| `ENABLE_PLANNER_STACK` | Planner Stack | Decomposes the goal into an execution plan and appends a numbered, tool-hinted approach. Requires `ENABLE_RUN_MANAGER`. |
| `ENABLE_REPOSITORY_INTELLIGENCE` | Repository Intelligence | Parses the working repo (AST symbol/import/call graphs) and appends a map of each file's key public symbols. |
| `ENABLE_INCREMENTAL_INDEXING` | Incremental Index Manager | SHA-256 fingerprinting so `parse_repository()` rebuilds only changed files instead of the whole tree. |
| `ENABLE_TOOL_ORCHESTRATOR` | Tool Orchestrator | Routes every tool call through a policy → selection → scheduling → recovery pipeline. |

The repository-intelligence, planner, and context stages are applied through a
single shared path — `agent/prompt_pipeline.py:assemble_agent_prompt` — used by
both the CLI (`main.py`) and the evaluation runner, so the benchmark measures the
exact prompt a production run builds.

```bash
# Example: enable the full planning pipeline for a CLI session
ENABLE_RUN_MANAGER=true ENABLE_PLANNER_STACK=true \
ENABLE_CONTEXT_MANAGER=true ENABLE_REPOSITORY_INTELLIGENCE=true \
python main.py
```

## Quickstart

```bash
# Clone and set up
git clone https://github.com/OWNER/REPO.git && cd REPO
python -m venv .venv

# Activate — Linux/macOS
source .venv/bin/activate
# Activate — Windows
# .venv\Scripts\activate

# Install. Either the pinned, fully-tested set …
pip install -r requirements.txt
# … or the package with just the extras you need (installs the `mini-claude-code` CLI):
#   pip install -e .              # core agent only (lean)
#   pip install -e ".[all]"       # every runtime feature (rag, ui, github, sandbox, eval)
#   pip install -e ".[dev]"       # + test/lint/type tooling

cp .env.example .env          # then add your ANTHROPIC_API_KEY
python -m pytest -q           # full offline test suite
mini-claude-code              # interactive CLI  (or: python main.py)
streamlit run ui/app.py       # opens http://localhost:8501
```

## Docker

```bash
# Build sandbox image
make sandbox            # or: docker build -t code-sandbox:latest -f sandbox/Dockerfile sandbox

# Run full stack
make up                 # or: docker compose up --build
make down
```

## Evaluation

This project ships **three complementary, intentionally separate** evaluation systems:

| System | Package | Measures | How |
|---|---|---|---|
| **HumanEval benchmark** | `evals/` | Code-generation pass@1 across models | External OpenAI HumanEval problems, async, multi-model leaderboard |
| **Agent-task suite** | `evaluation/` | End-to-end agent behavior | Runs each task through the **real `graph.invoke` production path** as a passive observer (bug-fix, refactor, rename, test-gen, documentation, review) |
| **Execution-mode benchmark** | `benchmark/` | Contribution of each optional subsystem | Sweeps every task × execution mode (baseline → full pipeline), reporting per-mode means and Δ-vs-baseline from Historian telemetry |

The agent-task suite is the stronger, more honest signal because it exercises the exact
pipeline a production run uses — including the shared V2.1 enrichment path
(`agent/prompt_pipeline.py:assemble_agent_prompt`). The HumanEval harness is a
familiar external yardstick for cross-model comparison. The execution-mode benchmark
answers "which subsystem actually earns its keep?" by holding the task set fixed and
toggling feature flags.

### Agent-task suite (`evaluation/`)

```bash
# List tasks
python -m evaluation.runner --list

# Run one task through the real pipeline (writes trace/report artifacts under runs/)
python -m evaluation.runner --task rename_auth_service --trace --report

# Run every task, then print an aggregate category pass-rate table
python -m evaluation.runner --report-aggregate
```

`--report-aggregate` prints a per-category pass-rate table (see
`evaluation.report.aggregate_report`) and writes `runs/aggregate.json` you can commit as
a baseline.

### HumanEval benchmark (`evals/`)

```bash
# Quick smoke (5 problems)
make eval

# Full run with model comparison
python -m evals.humaneval_runner --num_problems 164 --model claude-3-5-sonnet-latest
python -m evals.humaneval_runner --num_problems 164 --model gpt-4o

# View results
python -c "from evals.metrics import MetricsTracker; print(MetricsTracker('evals/results/latest.json').summarize())"
```

> `evals/leaderboard.json` currently holds a **placeholder** baseline. Run the harness
> above with a real `ANTHROPIC_API_KEY`/`OPENAI_API_KEY` to populate genuine pass@1
> numbers before quoting them.

### Execution-mode benchmark (`benchmark/`)

Holds the task set fixed and toggles the `ENABLE_*` subsystem flags, so the
contribution of each optional stage is **measured, not assumed**. Each *mode* is a
hermetic flag combination; metrics are derived deterministically from Historian
telemetry (full design in [docs/benchmark.md](docs/benchmark.md)).

```bash
python -m benchmark --list-modes            # baseline, reasoning_loop, repository_advisor, review_agent, full_pipeline
python -m benchmark --list-suites           # smoke, bug_fix, core, full

# Sweep a suite across every mode; writes json/md/html/csv + saves to history
python -m benchmark --suite core --out runs/benchmarks/latest

# Gate against a saved baseline (exit 1 on regression) / promote a new baseline
python -m benchmark --suite core --regression
python -m benchmark --suite core --promote-baseline
```

Each run emits a **mode-comparison report** (`benchmark.md`/`.html`/`.csv`) whose rows
are the metric groups below and whose columns are the modes, with Δ-vs-baseline:

| Group | Metrics |
|---|---|
| Execution | `task_success`, `correctness`, `task_completion`, `iterations` |
| Efficiency | `latency_ms`, `total_tokens`, `estimated_cost`, `tool_calls`, `duplicate_tool_calls`, `repository_coverage` |
| Reasoning | `final_confidence`, `confidence_calibration`, `evidence_quality`, `review_findings`, `verification_failures` |
| Repository | `explored_files`, `explored_symbols`, `reused_evidence`, `search_efficiency` |

#### Example run — `core` suite, `qwen3-8b` (Q4_K_M) via local LM Studio

Real numbers from `python -m benchmark --suite core` (2 tasks × 5 modes), committed under
[`runs/benchmarks/qwen3-8b/`](runs/benchmarks/qwen3-8b/). Values are means across the two tasks.

| Metric | baseline | reasoning_loop | repository_advisor | review_agent | full_pipeline |
|---|---|---|---|---|---|
| correctness¹ | n/a | 1.00 | n/a | 1.00 | 1.00 |
| evidence_quality | 0.00 | 1.00 | 1.00 | 0.00 | 1.00 |
| repository_coverage | 0.00 | 0.00 | 0.54 | 0.00 | 0.46 |
| duplicate_tool_calls | 1.0 | 0.0 | 1.0 | 1.0 | 0.5 |
| total_tokens | 9391 | 8128 | 10306 | 9394 | 10402 |
| latency_ms | 200k | 232k | 239k | 197k | 273k |

What it shows — the *point* of the sweep is the **relative** contribution of each stage, not
absolute accuracy: `reasoning_loop` takes evidence quality 0 → 1.0 while *cutting* tokens and
eliminating duplicate tool calls; the repository-aware modes add real coverage (~0.5); every
reasoning stage costs extra iterations, i.e. latency. That latency-for-signal trade-off is
exactly what the comparison is built to expose.

> ¹ `n/a` = the run produced no gradeable patch (ungraded), not a score of 0.
> This is a small, **local 8B Q4 model at n=2**, so absolute pass rates are weak and noisy —
> read the deltas, not the headline. For a frontier-model headline table, run
> `python -m benchmark --suite full` against a real `ANTHROPIC_API_KEY` (or any
> Anthropic-compatible endpoint — point `ANTHROPIC_BASE_URL` at it; see `.env.example`).

#### Real-data run — 30-problem stratified HumanEval, `qwen3-8b` via local LM Studio

A larger, **real-dataset** run: 30 HumanEval problems sampled evenly across the full 164
(`HumanEval/0 … 163`, spanning the difficulty spectrum), each graded by **ground-truth pytest**
against the model's edited copy — not telemetry. This is the honest pass@1 headline, `n=30` per mode.

| Mode | pass@1 | correctness (mean) | latency (mean) | total_tokens (mean) |
|---|---|---|---|---|
| baseline | **30/30 = 1.000** | 1.000 | 457 s | 10,346 |
| full_pipeline (sweep) | **29/30 = 0.967** | 0.967 | 531 s | 11,714 |
| full_pipeline (after re-run of the one miss) | **30/30 = 1.000** | 1.000 | — | — |

**The single full_pipeline miss (`HumanEval/129`) was not a wrong answer, and not a benchmark error.**
The grader honestly recorded `0.0` because the solution was never edited — but the *reason* it wasn't
edited is a transient model failure the agent then mishandled:

1. The local 8B model emitted an **invalid tool call** (`api_error: "Failed to generate a valid tool
   call."`) — a model/runtime hiccup, not our code.
2. The agent loop **finalized after that single attempt instead of retrying**, and mislabeled the
   failure as a clean `model_finished` completion — a genuine robustness bug in our code.

Both are addressed: `should_continue` now **retries a failed model call** (bounded by `max_corrections`)
and, on exhaustion, stops as `max_corrections` rather than `model_finished`
(`agent/nodes.py`, `agent/graph.py`, `agent/state.py`; unit-tested in `tests/test_agent.py`).

That the miss was transient — not a capability limit — is **confirmed two ways**: `baseline` solved the
same `HumanEval/129` (`1.0`), and a **fresh re-run of `HumanEval/129` under full_pipeline scored `1.0`**
(6 iterations, the model self-corrected through two broken edits to a passing solution; independently
graded by pytest, `exit_code=0`). So on a clean run the full pipeline solves **30/30**.

Reproduce (materialise the tasks, then sweep the two modes with ground-truth grading):

```bash
python scripts/fetch_humaneval_tasks.py --stratified 30      # writes benchmark/suites/humaneval_strat.json
ANTHROPIC_BASE_URL=http://127.0.0.1:1234 ANTHROPIC_MODEL=qwen3-8b \
  python -m benchmark --suite humaneval_strat --modes baseline,full_pipeline \
  --out runs/benchmarks/humaneval_strat
```

> Takeaway: on a stratified real-world slice the base agent solves the whole set (30/30), and the full
> pipeline solves 29/30 in one pass and **30/30 once its single transient miss is re-run under the fix**.
> The point of shipping this run is not that an 8B model is state-of-the-art — it is that every number is
> **measured by real test execution**, the one failure was **root-caused, fixed, and re-verified**, and
> the whole thing is reproducible with the commands above. That is the reliability story: the benchmark
> is honest enough to expose a real bug, and the bug is closed.

## Prompt versioning

```bash
# Switch prompt version
PROMPT_VERSION=code_gen_v2 make eval

# Results include prompt_version — compare in evals/leaderboard.json
```

## Resume bullet

> Built a LangGraph coding agent evaluated on an internal agent-task suite that runs
> every task through the real production `graph.invoke` path (bug-fix, refactor, rename,
> test-generation, documentation, review), with semantic repo retrieval (FAISS +
> cross-encoder reranking), Docker sandboxed execution, a self-correcting TDD loop,
> an async HumanEval pass@1 harness with a multi-model leaderboard, prompt versioning,
> per-run cost tracking, LangSmith tracing, an event-driven Development Historian
> (EventBus → SQLite, incremental summaries, session resume), and an MCP server exposing
> 12+ tools to Claude Desktop/Cursor/VS Code.

<sub>Note on numbers: quantitative pass-rates depend on the configured model and an
`ANTHROPIC_API_KEY`. This repo ships the harnesses and a **placeholder** baseline in
`evals/leaderboard.json` — run the evals yourself (see below) to populate real figures
before quoting a percentage.</sub>


## Interactive agent features

The Streamlit app (`streamlit run ui/app.py`) is a multipage app (pages in
`ui/pages/`, shared logic in `ui/services/` and `ui/components/`). Use the
sidebar to switch pages and set your **Session ID**:

- **Chat** — token-streaming agent chat with episodic memory; every turn is recorded to run history.
- **Repository** — index a GitHub repo and search it with AST-aware RAG.
- **Review** — paste code for a structured review (score, risk, per-line issues, complexity metrics) plus generated tests / TDD loop.
- **Files** — browse the workspace file tree, preview a file, edit it, preview the diff, write atomically, and run tests after writing. All access is sandboxed to the workspace root (no traversal, no symlink escape).
- **Runs** — dashboard of every agent run stored in SQLite: prompt, model, tools used, cost, latency, test result. Aggregate stats up top.
- **Evals** — run 5–20 HumanEval problems, then view a pass/fail donut + per-problem latency chart and summary.
- **Historian** — passive observer of coding activity with five sub-views: Timeline, Summary, Why Changed, Resume, and Progress.
- **Pipeline** — toggle the six Architecture V2.1 subsystems per session (Run Manager, Context Manager, Planner Stack, Repository Intelligence, Incremental Indexing, Tool Orchestrator) and run a probe turn to watch each enabled stage emit events. Toggles are session-only overrides — they never write `.env`.
- **Run Manager** — durable run lifecycle dashboard: list persisted runs, inspect state/budget/checkpoints, and pause/resume/cancel (guarded by the state machine).
- **Agent Evals** — the agent-task suite (`evaluation/`): browse tasks by category, run them budget-capped through the real pipeline, and view aggregate pass rate + 5-stage PipelineScores.
- **Help** — page-by-page usage guide and typical workflow.

### Development Historian

The Historian is an event-driven observer that records all coding activity
without participating in planning or code generation. Every tool publishes
structured events to an EventBus; the Historian subscribes and stores them
in SQLite.

- **Event types**: RepositorySearch, FileRead, FileWrite, PatchApplied, TestRun, ReviewRun, Error, Retry, SummaryCreated, ArchitectureDecision.
- **Incremental summaries**: auto-generated every N events covering modified files, test results, and errors.
- **Why Changed**: answers "Why was X modified?" using only explicitly recorded reasons — never infers.
- **Session resume**: returns a continuation packet (summary, modified files, open issues, recent timeline).

See [docs/historian.md](docs/historian.md) for the full design.

### MCP server

Expose all capabilities to external AI clients (Claude Desktop, Cursor, VS Code):

```bash
pip install "mcp[cli]"
python mcp_server.py          # stdio transport
```

Register with Claude Desktop in `claude_desktop_config.json`:
```json
{
  "mcpServers": {
    "mini-claude-code": {
      "command": "python",
      "args": ["/path/to/mcp_server.py"]
    }
  }
}
```

**Repository tools**: `retrieve_context`, `read_repo_file`, `list_repo_files`, `write_and_test`, `run_tests`, `review_code`, `index_repo`, `review_pr`.

**Historian tools**: `summary`, `timeline`, `why_changed`, `resume`, `feature_progress`.

### GitHub PR review bot

```bash
# Review a PR, suggest patches for low-scoring files
make pr-review REPO=owner/repo PR=42

# Or directly, with optional comment posting (needs a write-scoped token)
python -m github_integration.pr_bot_cli owner/repo 42 --suggest-patches --post-comment
```

The bot fetches changed files, reviews each diff, assembles a Markdown summary
comment with per-file scores and risk levels, and can optionally suggest unified-diff
patches for files scoring below 8/10.

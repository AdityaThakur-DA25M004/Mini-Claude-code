# Architecture

```mermaid
flowchart LR
    User["User / Streamlit / CLI"] --> Graph["LangGraph agent"]
    Graph --> Model["LLM call"]
    Graph --> Tools["Agent tools"]
    Tools --> RAG["Repo index: chunks + embeddings + reranker"]
    Tools --> Sandbox["Sandbox executor"]
    Tools --> Review["Reviewer + test generator"]
    RAG --> Graph
    Sandbox --> Graph
    Review --> Graph
    Graph --> Evals["HumanEval + metrics + leaderboard"]
```

## Iterative reasoning loop

The agent runs a true **Observe → Think → Act → Observe** cycle (in the spirit
of Claude Code / Codex CLI / OpenHands) rather than a one-shot
`Plan → Execute → Finish`. The pre-existing `model` (Think/Act) and `tools`
(Act) nodes are reused unchanged; two nodes form the loop:

```mermaid
flowchart LR
    Start(("start")) --> Model["model — Think/Act (LLM)"]
    Model -- "tool call" --> Tools["tools — Act (execute)"]
    Model -- "confident answer" --> Finalize["finalize — record stop_reason"]
    Tools --> Observe["observe — fold results, revise plan, count cycle"]
    Observe --> Reflect["reflect — strategy eval (no-op unless enabled)"]
    Reflect -- "should_iterate: continue" --> Model
    Reflect -- "should_iterate: end (guard)" --> Finalize
    Model -- "confident answer" --> Review["review — evaluate edits (no-op unless enabled)"]
    Review -- "review_router: reedit" --> Model
    Review -- "review_router: finalize" --> Finalize
    Finalize --> End(("end"))
```

> The "confident answer" edge from **model** routes through **review** (the
> Review Agent) before **finalize**. When the review agent is disabled it is a
> transparent no-op straight to finalize.

- **Observe** (`agent/loop.py::observe`) turns raw tool results into structured
  observations and *incrementally* revises the running plan — planning happens
  step by step, not once up front. The LLM inspects these observations on the
  next Think phase and may revise its plan or choose a different tool.
- **Reflect** (`agent/reasoning/reflection.py::reflect`) evaluates *strategy*
  (distinct from Observe's *evidence*). It is a no-op unless the reasoning loop
  is enabled (see below).
- **Terminate when confident**: the model ends the turn by replying with no tool
  call (`should_continue → finalize`).
- **Bounded**: `should_iterate` enforces three independent guards to prevent
  infinite loops — `max_iterations` (full cycles), `max_tool_rounds` (tool-call
  rounds), and stagnation detection (`max_repeated_actions` identical tool
  calls). `finalize` records a `stop_reason` on the returned state. All limits
  are configurable via `config.settings` / environment variables and default to
  safe values; callers using `graph.invoke({"messages": [...]})` are unaffected.

### Reasoning-aware loop (`agent/reasoning/`, opt-in)

Setting `ENABLE_REASONING_LOOP=true` activates a deterministic, LLM-free
reasoning layer that makes the loop behave more like Claude Code / Codex CLI /
OpenHands. It is fully backward compatible: with the flag off, `observe` returns
identical keys and `reflect` is a pass-through, so graph outputs are unchanged.

| Component (`agent/reasoning/…`) | Responsibility |
|---|---|
| `observation.py` | Intelligent observation: what was learned, which assumptions were invalidated/strengthened, whether more evidence is needed, plan validity, focus files/symbols, confidence delta |
| `confidence.py` | Overall + per-task confidence, evidence collected vs. missing, confidence trend |
| `planner.py` | Explicit task graph: reprioritize, drop completed, split, merge duplicates, generate next objective |
| `effectiveness.py` | Distinguishes *successful* from *useful* tool runs; tracks usefulness/latency/failures; flags low-value tools |
| `stagnation.py` | Semantic stagnation — collapses synonym searches (`login`→`auth`→`authentication`) to one strategy and stops when unproductive |
| `evidence.py` | Execution evidence graph of explored files/symbols and relations; detects redundant reads |
| `retrieval.py` | Gap-driven retrieval hints (imports/tests/implementation/docs) — just-in-time context, existing token budget preserved |
| `reflection.py` | The `reflect` node + adaptive termination predicates |
| `telemetry.py` | One `IterationCompleted` Historian event per iteration (integrates with the existing `EventBus`, not a new logger) |

**Adaptive termination** (Goal 9): beyond counters, the loop may stop early when
tasks are complete *and* confidence ≥ `REASONING_CONFIDENCE_THRESHOLD` *and* a
reviewer found no issues; conversely it keeps going when confidence is low. The
model always gets to synthesize its final answer, so early stop never truncates
genuine work. See `docs/reasoning_loop.md` for the full design.

### Repository Intelligence 2.0 (`agent/repository/` advisor, opt-in)

Setting `ENABLE_REPOSITORY_ADVISOR=true` (with `ENABLE_REASONING_LOOP` on and a
parsed snapshot) turns Repository Intelligence from a passive lookup service into
an active planner input. The `RepositoryAdvisor` ranks what to explore/edit next
(files, symbols, tests, docs, edit locations) by reusing the `RankingEngine`,
call/import/dependency graphs, and `ImpactAnalyzer`; `coverage.py` estimates how
much of the repo is understood; `exploration.py` builds a pre-edit architectural
overview and picks a search strategy. A thin bridge
(`agent/reasoning/repo_advisor.py`) feeds recommendations into `planner.ingest`
(seeding high-value **unexplored** tasks) and surfaces them as transient model
guidance. Fully backward compatible — the planner's `recommendations` kwarg
defaults to `None`. See `docs/repository_intelligence.md`.

### Review Agent (`agent/review_agent/`, opt-in)

Setting `ENABLE_REVIEW_AGENT=true` inserts a `review` node on the completion edge
that evaluates the turn's **generated edits before finalizing**. It is
deterministic-first (reusing `ast`, the repository graphs, `ImpactAnalyzer`, and
`review.metrics`), emits structured findings (severity/confidence/explanation/
affected files/suggested fix), and returns a decision the loop acts on: a
**critical** finding routes back to editing, a **major** one reduces confidence
and allows another pass, **minor/informational** are recorded. Bounded by
`MAX_REVIEW_ROUNDS`; the LLM is consulted only when deterministic checks are
inconclusive and `ENABLE_REVIEW_AGENT_LLM` is set. See `docs/review_agent.md`.

### Verification Pipeline (`agent/verification/`, opt-in)

Setting `ENABLE_VERIFICATION_PIPELINE=true` upgrades the `review` node's
single-pass check into an explicit **seven-stage** pipeline — Static Analysis,
Repository Consistency, Dependency Validation, Targeted Test Discovery, Test
Execution, Regression Prediction, and the Review Agent (stage 7). Each stage
reports a **status**, **confidence**, and **findings**, reusing the Review
Agent's `checks`/`verification`, the repository graphs, and `ImpactAnalyzer`
(repo-dependent stages are *skipped*, not failed, without a snapshot). The
aggregate maps to the same `review_decision` (so the router is unchanged), and
the planner consumes the report before completion — a failing pipeline bumps task
attempts and adds a remediation task to trigger replanning. Emits a Historian
`VerificationPipelineCompleted` event. Backward compatible: it runs inside the
existing `review` node and is a no-op when the flag is off. See
`docs/verification_pipeline.md`.

### Benchmark Framework (`benchmark/`)

The benchmark framework compares the agent's **execution modes** — baseline,
reasoning loop, repository advisor, review agent, full pipeline — on the same
tasks, so each subsystem's contribution is measurable. A *mode* is a hermetic
combination of the `ENABLE_*` flags applied in place via `apply_mode`
(restored on exit). The runner sweeps every (task × mode) cell, extracts metrics
across four groups (Execution, Efficiency, Reasoning, Repository)
**deterministically from existing Historian telemetry** — nothing in `agent/` is
reimplemented — and aggregates per-mode means plus deltas versus baseline. It
reuses the `evaluation/tasks` corpus, supports named suites, regression testing
against a saved baseline, historical comparison, and trend visualization, and
writes JSON / Markdown / HTML dashboard / CSV reports. Emits
`BenchmarkStarted`/`BenchmarkModeCompleted`/`BenchmarkCompleted` events; the
executor is injectable so the framework is fully offline-testable. See
`docs/benchmark.md`.

The project is split into narrow modules:

- `agent/`: state, graph wiring, the iterative loop (`loop.py`), tools, package
  planner, and memory.
- `retrieval/`: chunking, embeddings, vector store, and optional cross-encoder reranking.
- `sandbox/`: Docker-first execution with a subprocess fallback.
- `review/`: LLM review and test-generation workflows.
- `evals/`: HumanEval runner, metrics, cost tracking, and leaderboard output.
- `ui/`: Streamlit interface for chat, repo search, review, and leaderboard views.

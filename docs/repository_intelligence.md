# Repository Intelligence 2.0 — the Repository Advisor

Repository Intelligence started as a **passive lookup service**: parse a repo,
build symbol/import/call/dependency graphs, answer questions. Repository
Intelligence 2.0 makes it an **active reasoning input** — a *Repository Advisor*
that ranks what to explore or edit next, estimates how much of the repo is
understood, and steers the planner. It does not replace anything: it is a thin,
deterministic layer over the existing `agent/repository/` components.

## Design principles

1. **Reuse, don't replace.** The advisor orchestrates the existing
   `RankingEngine`, `CallGraph`/`ImportGraph`/`DependencyGraph`, `RepositoryMap`,
   and `ImpactAnalyzer`. It adds no new parser or scoring model.
2. **Deterministic and offline.** No LLM, no network — every recommendation is a
   pure function of the parsed snapshot plus the loop's explored set, so it is
   fast and unit-testable.
3. **Doubly opt-in.** Static components stand alone. The loop integration runs
   only when `ENABLE_REASONING_LOOP` **and** `ENABLE_REPOSITORY_ADVISOR` are set
   *and* a snapshot has already been parsed. With the flag off, the planner
   receives `recommendations=None` and behaves exactly as before.

## Components (`agent/repository/`)

| Module | Responsibility |
|---|---|
| `advisor.py` (`RepositoryAdvisor.recommend`) | Ranked recommendations across files, symbols, classes, functions, tests, documentation, and likely edit locations (Req. 1) |
| `coverage.py` (`compute`) | Repository/explored coverage, per-subsystem confidence, unexplored high-value regions, understanding-sufficient signal (Req. 2, 7) |
| `exploration.py` (`build_overview`, `choose_strategy`) | Pre-edit architectural understanding + dynamic search-strategy selection (Req. 5, 6) |
| `advisor_util.py` | Shared path-matching (evidence graph ↔ snapshot), file centrality |
| `advisor_models.py` | Frozen models: `Recommendation`, `RecommendationSet`, `RepositoryCoverageReport`, `ArchitecturalOverview`, enums |

The `RepositoryManager` facade exposes them additively: `recommend()`,
`coverage()`, `architectural_overview()`, plus `snapshot()`/`has_snapshot()`. No
existing signature changed.

## Ranking signals (Req. 4)

`recommend` ranks candidates by combining, via the existing `RankingEngine` and
graphs:

- **semantic similarity** — caller/embedding score + name/qualified-name match;
- **task relevance** — symbol kind vs. task intent;
- **call-graph centrality** — frequently-called symbols rank higher;
- **import/dependency structure** — file fan-in feeds file centrality; test
  discovery follows dependents;
- **edit history / impact** — `ImpactAnalyzer` risk + direct callers weight edit
  locations (lower blast radius ranks higher);
- **evidence graph** — already-explored files/symbols are excluded so the loop
  stops re-reading what it has seen (Req. 3);
- **planner objectives** — the current objective is the ranking query.

## Exploration strategies (Req. 6)

`choose_strategy(task_type, coverage, objective)` picks:

| Strategy | When |
|---|---|
| `breadth_first` | repo barely explored *and* the objective is vague |
| `focused` | a specific objective; chase the most relevant symbols |
| `edit_verification` | an edit/fix/refactor is imminent — surface edit sites + blast radius |
| `test_discovery` | a test/verify task — locate the tests that exercise the target |

## Stopping (Req. 7)

`coverage.compute` sets `understanding_sufficient` once a healthy share of the
repository's *high-value* files has been explored. The reasoning loop reads this
from plain state (`repo_coverage`) in
`reflection.should_stop_adaptively`, which may then return
`repository_understood` — but only in combination with completed tasks and
adequate confidence, so it never truncates genuine work.

## Loop integration (`agent/reasoning/repo_advisor.py`)

`observe → _reasoning_enrichment` consults the advisor **before** planning:

1. derive the objective (planner's next objective or the goal) and task type;
2. `RepositoryManager.recommend(...)` with the evidence graph's explored set;
3. `RepositoryManager.coverage(...)`;
4. thread the recommendations into `planner.ingest(..., recommendations=...)`,
   which seeds high-value **unexplored** file/edit tasks;
5. fold `repo_recommendations` / `repo_coverage` into observe's output.

`call_model` then injects the top recommendations and coverage as a **transient**
guidance system message (never persisted), so the model explores structurally.

## Configuration

| Env var | Default | Meaning |
|---|---|---|
| `ENABLE_REPOSITORY_ADVISOR` | `false` | Let the advisor steer planning (requires `ENABLE_REASONING_LOOP` + a parsed snapshot) |

## Backward compatibility

New modules, new optional state fields (`total=False`), additive manager methods,
one optional `planner.ingest` kwarg, and one flag defaulting off. With the flag
off nothing new runs in the hot path; `graph.invoke`/`graph.stream`/`SimpleGraph`
are untouched.

# Verification Pipeline

The Verification Pipeline replaces the Review Agent's single-pass completion
check with an explicit, **staged** verification that runs on the completion edge
— before the loop finalizes. Each stage produces a **status**, a **confidence**,
and structured **findings**; the planner consumes the aggregate result before
final completion, and a failing pipeline triggers replanning.

It reuses every existing analysis primitive (the Review Agent's deterministic
`checks`, its completion `verification` helpers, the repository graphs, and
`ImpactAnalyzer`) — nothing is re-implemented. The Review Agent itself is the
pipeline's final stage.

## Where it runs

```
model --should_continue "end"--> review --review_router--> model | finalize
```

The same `review` node gates completion. With `ENABLE_VERIFICATION_PIPELINE` set,
that node runs the staged pipeline instead of the Review Agent alone; the router
is unchanged because the pipeline emits the same `review_decision`. It is a no-op
(routes straight to `finalize`) unless a completion gate is enabled
(`ENABLE_VERIFICATION_PIPELINE` **or** `ENABLE_REVIEW_AGENT`) and the turn
actually generated edits.

## The seven stages

Each stage reuses existing infrastructure and reports `status` / `confidence` /
`findings`. Repository-dependent stages are **skipped** (not failed) when no
snapshot has been parsed.

| # | Stage | What it checks (reused infra) |
|---|---|---|
| 1 | **Static Analysis** | syntax (`ast.parse`), style, maintainability (`review.metrics`), unnecessary/empty edits |
| 2 | **Repository Consistency** | duplicated logic — a public name already defined elsewhere (`SymbolIndex`) |
| 3 | **Dependency Validation** | internal imports resolve to real modules; new import cycles (`DependencyGraph`) |
| 4 | **Targeted Test Discovery** | uncovered public callables + impacted tests via `DependencyGraph.dependents_of` |
| 5 | **Test Execution** | edits landed (not rolled back / not failing) and impacted tests were run |
| 6 | **Regression Prediction** | blast radius of edited public symbols (`ImpactAnalyzer`) |
| 7 | **Review Agent** | holistic completion verification (planned tasks, edit scope, confidence justified) + optional LLM escalation |

## Status & confidence

- **Stage status** — `failed` on any critical finding, `warning` on any
  major/minor, `passed` otherwise, `skipped` when the stage could not run.
- **Stage confidence** — `1.0` when clean, decreasing with finding severity ×
  the check's own confidence.
- **Overall status** — `failed` if any graded stage failed, else `warning`, else
  `passed` (skipped stages are ignored).
- **Overall confidence** — the mean of graded-stage confidences, or the minimum
  when the pipeline failed (weakest-link).

## Decision, planner integration & replanning

The aggregate findings map to the same decision the loop already understands:

| Worst finding | Decision | Loop effect |
|---|---|---|
| Critical | `return_to_editing` | route back to `model` to fix it |
| Major | `iterate` | reduce confidence, allow another pass |
| Minor / Informational | `accept` | record only, finalize |

**Before final completion**, the planner consumes the report:
`planner.record_verification(task_graph, report)` bumps `attempts` on the active
tasks (which `reflection.reflect_on` reads to set `should_replan`) and, on a hard
failure, appends an explicit *"fix verification failures (…)"* remediation task —
so the run has open work again and **replans** instead of finishing. An accepted
report is a no-op. Re-edits stay bounded by `MAX_REVIEW_ROUNDS`.

## Telemetry

Each pass emits one Historian `VerificationPipelineCompleted` event carrying the
per-stage statuses, the aggregate decision, finding counts by severity, overall
confidence, the confidence change, and duration — on the same timeline as file
writes and test runs.

## Configuration

| Env var | Default | Meaning |
|---|---|---|
| `ENABLE_VERIFICATION_PIPELINE` | `false` | Gate completion with the staged pipeline (Review Agent becomes stage 7) |
| `ENABLE_REVIEW_AGENT_LLM` | `false` | Allow the stage-7 LLM escalation when the deterministic stages are inconclusive |
| `MAX_REVIEW_ROUNDS` | `2` | Max review-driven re-edit passes per turn |

## Backward compatibility

New package `agent/verification/`, new optional `AgentState` fields
(`verification_report`, `verification_stages`), and a flag defaulting off. The
graph topology is unchanged — the pipeline runs inside the existing `review`
node. When the flag is off, the node behaves exactly as before (Review Agent, or
a no-op when that is also off). No public API changed; `graph.invoke` /
`graph.stream` / `SimpleGraph` are untouched. See also `docs/review_agent.md`.

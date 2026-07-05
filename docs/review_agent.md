# Review Agent

The Review Agent evaluates **generated edits before completion**. It is *not*
another planner: it produces structured **findings** and a **decision** that the
loop consumes. It runs on the completion edge — when the model answers without a
tool call — and can send execution back to editing before the turn finalizes.

Deterministic first: every check is decidable from the source text plus the
repository graphs. The LLM is consulted only when deterministic analysis cannot
decide *and* a sub-flag is set.

## Where it runs

```
model --should_continue "end"--> review --review_router--> model | finalize
```

`review` is a no-op (routes straight to `finalize`) unless `ENABLE_REVIEW_AGENT`
is set and the turn actually generated edits, so the default completion path is
unchanged.

## What it reviews

Generated patches / modified files (captured from `edit_file` and
`write_and_test` tool calls, with test outcomes), against the planner goals, the
Repository Advisor recommendations, and the evidence graph.

| Concern | How (deterministic) |
|---|---|
| Correctness | `ast.parse` — a syntax error is an unambiguous **critical** |
| Regression risk | `ImpactAnalyzer` blast radius of edited public symbols |
| Missing tests | no test references the edited public callables (`SymbolIndex`) |
| Duplicated logic | edited function name already defined in another file |
| Unnecessary edits | empty / whitespace-only content |
| Architectural consistency | imports of internal modules absent from the snapshot |
| Style | tabs, trailing whitespace, over-long lines |
| Maintainability | `review.metrics.analyse` maintainability index / complexity |
| Missing edge cases | *(LLM escalation — deterministic checks can't decide)* |

## Verification (completion checks)

Beyond per-edit quality, it verifies the turn is really done:

- **requested task completed** — no edit rolled back / tests failing;
- **all planned tasks completed** — reasoning planner has no open tasks;
- **edit scope matches planner** — edited files were in the planned/advised scope;
- **impacted tests identified** — tests depending on edited modules were run;
- **confidence justified** — high confidence isn't paired with missing evidence,
  open tasks, or unrun impacted tests.

## Findings

Each finding carries **severity** (`critical` / `major` / `minor` /
`informational`), **confidence** (0–1), **category**, **explanation**,
**affected_files**, and a **suggested_fix**.

## Decision & integration

| Finding severity | Decision | Loop effect |
|---|---|---|
| Critical | `return_to_editing` | route back to `model` to fix it |
| Major | `iterate` | reduce confidence, allow another pass |
| Minor / Informational | `accept` | record only, finalize |

Re-edits are bounded by `MAX_REVIEW_ROUNDS` (default 2) so review can never loop
forever. On a re-edit the unresolved critical/major findings are injected as a
**transient** guidance system message (never persisted) so the model knows what
to fix.

## Telemetry

Each pass emits one Historian `ReviewAgentCompleted` event carrying the finding
counts by severity, the decision, review duration, confidence change, and the
verification summary — on the same timeline as file writes and test runs.

## Configuration

| Env var | Default | Meaning |
|---|---|---|
| `ENABLE_REVIEW_AGENT` | `false` | Gate completion with the Review Agent |
| `ENABLE_REVIEW_AGENT_LLM` | `false` | Allow LLM escalation when deterministic checks are inconclusive |
| `MAX_REVIEW_ROUNDS` | `2` | Max review-driven re-edit passes per turn |

## Backward compatibility

New package `agent/review_agent/`, new optional `AgentState` fields, one new
graph node that is a pure no-op when disabled, and flags defaulting off. It
reuses `ast`, the repository graphs/`ImpactAnalyzer`, the reasoning planner/
confidence/evidence, and `review.reviewer.Reviewer` (LLM). No public API changed;
`graph.invoke`/`graph.stream`/`SimpleGraph` are untouched.

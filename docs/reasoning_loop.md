# Reasoning-aware iterative loop

This document describes the reasoning layer added on top of the base
Observe → Think → Act → Observe loop (`agent/loop.py`). It evolves the agent
toward Claude Code / Codex CLI / OpenHands behavior **without rewriting the
graph** and **without changing default behavior**.

## Design principles

1. **Reuse, don't replace.** The `model` and `tools` nodes are untouched. Exactly
   one new node (`reflect`) is added, because observation (evidence) and
   reflection (strategy) are genuinely distinct concerns. All other capabilities
   are pure functions invoked from `observe`/`reflect`/`should_iterate`.
2. **Deterministic and cheap.** Every component is LLM-free and I/O-free (the
   `ReflectionEngine` philosophy from the Planner Stack), so the loop stays fast
   and unit-testable offline.
3. **Opt-in and backward compatible.** Everything is gated by
   `settings.enable_reasoning_loop` (default `false`). Flag off ⇒ `observe`
   returns identical keys, `reflect` returns `{}`, and `should_iterate` uses only
   the original counter/stagnation guards. `graph.invoke` / `graph.stream` /
   `SimpleGraph` are unchanged. Every new `AgentState` field is optional.

## The cycle

```
model → tools → observe → reflect → (should_iterate) → model | finalize
```

`observe` runs the reasoning pipeline (when enabled) in this order, each stage
building on the last:

1. **`observation.analyze`** — reasoning-aware view of the newest tool outputs.
2. **`confidence.update`** — fold the observation's confidence delta into overall
   confidence + evidence (collected/missing) and the trend window.
3. **`evidence.update`** — record explored files/symbols and their relations.
4. **`effectiveness.record`** — attribute usefulness/latency/failures per tool.
5. **`planner.ingest`** — update the task graph (discover, complete, merge,
   reprioritize) and compute the next objective.
6. **`stagnation.push`** — append a normalized *strategy key* for semantic
   stagnation detection.

`reflect` then evaluates strategy (effective? correct tool? replan? stuck?
cheaper strategy? enough evidence?), applies a small confidence nudge, derives
gap-driven retrieval hints, appends a bounded reasoning trace, and publishes one
`IterationCompleted` event to the Historian.

`call_model` injects a **transient** guidance system message (next objective,
retrieval hints, low-value tools to avoid) — never persisted to `messages`.

## Stopping conditions

`should_iterate` ends the loop when any of these fire (first four are the
original guards and always apply):

| Reason (`stop_reason`) | Trigger |
|---|---|
| `max_iterations` | full Observe cycles ≥ `MAX_ITERATIONS` |
| `max_tool_rounds` | tool rounds ≥ `MAX_TOOL_ROUNDS` |
| `max_corrections` | corrections ≥ `MAX_CORRECTIONS` |
| `stagnation` | identical action signature ≥ `MAX_REPEATED_ACTIONS` |
| `semantic_stagnation` | same *strategy* pursued unproductively ≥ `MAX_SEMANTIC_REPEATS` (reasoning loop only) |
| `adaptive` | tasks complete + confidence ≥ `REASONING_CONFIDENCE_THRESHOLD` + reviewer clean, or (with `ENABLE_REPOSITORY_ADVISOR`) repository understanding sufficient + confident + tasks complete (reasoning loop only) |
| `model_finished` | model answered without a tool call |

Adaptive termination is intentionally conservative: it only stops early on a
strong combined signal, and low confidence never forces a stop (it routes back to
the model, which may still choose to answer).

## Configuration

| Env var | Default | Meaning |
|---|---|---|
| `ENABLE_REASONING_LOOP` | `false` | Master switch for the reasoning layer |
| `REASONING_CONFIDENCE_THRESHOLD` | `0.75` | Confidence needed for adaptive early stop |
| `MAX_SEMANTIC_REPEATS` | `3` | Unproductive same-strategy rounds before semantic stop |
| `MAX_ITERATIONS` | `25` | Full Observe→Think→Act cycles |
| `MAX_TOOL_ROUNDS` | `12` | Tool-call rounds |
| `MAX_REPEATED_ACTIONS` | `3` | Identical-action stagnation cap |

## Telemetry

Each iteration emits an `IterationCompleted` event on the global `EventBus`; a
subscribed `Historian` records it on the same timeline as file writes and test
runs. The event metadata carries the observation summary, plan status, confidence
(+delta), evidence counts, per-tool usefulness, reflection notes, and stop
rationale. Query via `Historian.timeline()` / `get_events(event_type="IterationCompleted")`.

## Extension points

- **Repository Intelligence 2.0:** the execution evidence graph is now
  cross-linked with the static repository graphs via the Repository Advisor
  (`ENABLE_REPOSITORY_ADVISOR`), which ranks next targets and feeds
  `planner.ingest`. See `docs/repository_intelligence.md`.
- **LLM-assisted reflection:** `reflect_on` is a pure function; a provider-backed
  variant could replace the deterministic heuristics behind the same interface,
  mirroring the `ReflectionProvider` protocol in the Planner Stack.

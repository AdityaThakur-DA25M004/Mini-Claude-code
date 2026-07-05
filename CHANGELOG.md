# Changelog

## Unreleased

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

# Implementation Order

Do not skip phases. Complete one phase before moving to the next.

## Phase 1
- Create the `Event` model (typed, per `docs/historian.md`)
- Create the `EventBus` interface
- Add unit tests for both before moving on

## Phase 2
- Modify existing tools (`agent/capabilities.py`) to emit events
- Cover: file read/write, patch apply, test run, review, repository search

## Phase 3
- Create the Historian service (subscriber, facts-only recording)

## Phase 4
- Add SQLite storage for raw events and summaries

## Phase 5
- Generate incremental summaries (every N events)

## Phase 6
- Expose the Historian as MCP tools (`docs/mcp_architecture.md`)

## Phase 7
- Integrate with the existing UI (Streamlit `ui/app.py`)

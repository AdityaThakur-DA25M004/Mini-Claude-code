# MCP Server Architecture

## Objective

Expose reusable project capabilities as MCP tools so they can be consumed by:

- Claude Desktop
- Codex CLI
- Cursor
- VSCode
- Windsurf
- Any MCP-compatible client

The existing LangGraph agent should continue to work.
The MCP server is an additional interface, not a replacement.

---

## High-Level Architecture

```
                AI Client
                     │
              MCP Protocol
                     │
         -------------------------
         │                       │
 Repository MCP          Historian MCP
```

---

## Repository MCP

Responsibilities:
- read_file
- write_file
- search_repository
- search_symbol
- apply_patch
- review_code
- run_tests

Repository MCP should reuse existing project code (`agent/capabilities.py`).
Never duplicate logic.

---

## Historian MCP

Responsibilities:
- get_summary
- get_timeline
- resume_project
- get_last_changes
- architecture_decisions
- feature_progress

The Historian never edits code. It only observes.

---

## Event Flow

```
Tool executes
↓
Publishes Event
↓
Event Bus
↓
Historian
↓
Persistent Storage
↓
Summary API
```

---

## Event Bus

Every tool publishes structured events. Example event types:

```python
FileEdited
PatchApplied
TestsExecuted
ReviewCompleted
RepositorySearch
```

The Historian subscribes to the bus. No tool calls the Historian directly.

---

## Storage

Historian stores:
- raw events
- summaries
- architecture decisions
- coding timeline

Storage implementation is abstract. SQLite is acceptable for now.
Future implementations may use PostgreSQL — the storage interface should
not leak SQLite-specific assumptions into the Historian or MCP layers.

---

## MCP Tools

Repository MCP:
- `search_repository()`
- `search_symbol()`
- `read_file()`
- `write_file()`
- `apply_patch()`
- `review_code()`
- `run_tests()`

Historian MCP:
- `summary()`
- `timeline()`
- `why_changed()`
- `resume()`
- `feature_progress()`

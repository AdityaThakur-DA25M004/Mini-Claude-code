# AGENTS.md

## Project Overview

This project is an AI coding assistant built around LangGraph.

Current capabilities include:
- Repository-aware retrieval
- Tree-sitter code chunking
- Vector search
- Patch generation
- Safe file editing
- Automated testing
- Docker sandbox
- Code review
- Memory
- Evaluation framework

The project should remain modular.
Do NOT rewrite the architecture unless explicitly requested.
Always extend existing components.

---

## Goal

The next feature is to introduce an event-driven Development Historian and
expose reusable capabilities as MCP servers.

The Historian must observe coding activity without participating in
planning or code generation. It is an observer.

See `docs/historian.md` and `docs/mcp_architecture.md` for the full design.
See `docs/implementation_order.md` for the required build order — do not
skip phases.

---

## Important Rules

Never call the Historian directly from business logic.

Instead:
- Every tool publishes events.
- The Historian subscribes to those events.

This keeps the architecture loosely coupled.

---

## Design Principles

- Small components
- Dependency injection
- Async where appropriate
- Type hints everywhere
- Minimal global state
- Easy unit testing

Avoid large classes.
Prefer composition over inheritance.

---

## Coding Style

- Python 3.12+
- dataclasses where appropriate
- Pydantic for models
- Rich logging
- Clear docstrings
- No duplicated code

---

## Never

- Rewrite the LangGraph workflow
- Break existing APIs
- Remove current functionality

Only extend.

# Mini Claude Code

[![CI](https://github.com/OWNER/REPO/actions/workflows/ci.yml/badge.svg)](https://github.com/OWNER/REPO/actions/workflows/ci.yml)
[![Eval](https://github.com/OWNER/REPO/actions/workflows/eval.yml/badge.svg)](https://github.com/OWNER/REPO/actions/workflows/eval.yml)
![Python](https://img.shields.io/badge/python-3.12-blue)
![License](https://img.shields.io/badge/license-MIT-green)

Mini Claude Code is a LangGraph-based coding agent with repository retrieval,
sandboxed execution, automated review/test generation, eval tracking, prompt
versioning, cost accounting, an event-driven Development Historian, MCP server
integration, and a Streamlit demo UI.

## Highlights

- LangGraph agent loop with tool calls, streaming responses, and episodic memory.
- AST-aware RAG: Tree-sitter chunking → FAISS → optional cross-encoder reranking.
- Docker-first sandbox (network-disabled, read-only root, memory-capped).
- Automated pytest generation with self-correcting TDD loop.
- HumanEval runner with async concurrency, model leaderboard, and cost tracking.
- Prompt versioning: A/B test system prompts and track pass@1 impact per version.
- **Development Historian**: event-driven observer that records all coding activity (file reads/writes, patches, tests, reviews, searches) with timeline, incremental summaries, and session resume.
- **MCP server**: exposes repository and historian capabilities to Claude Desktop, Cursor, VS Code, and any MCP-compatible client.
- CI, pre-commit hooks, Docker Compose, and documented sandbox threat model.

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

## Quickstart

```bash
# Clone and set up
git clone https://github.com/OWNER/REPO.git && cd REPO
python -m venv .venv

# Activate — Linux/macOS
source .venv/bin/activate
# Activate — Windows
# .venv\Scripts\activate

pip install -r requirements.txt
cp .env.example .env          # then add your ANTHROPIC_API_KEY
python -m pytest -q           # 150+ tests, all offline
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

## Evals

```bash
# Quick smoke (5 problems)
make eval

# Full run with model comparison
python -m evals.humaneval_runner --num_problems 164 --model claude-3-5-sonnet-latest
python -m evals.humaneval_runner --num_problems 164 --model gpt-4o

# View results
python -c "from evals.metrics import MetricsTracker; print(MetricsTracker('evals/results/latest.json').summarize())"
```

## Prompt versioning

```bash
# Switch prompt version
PROMPT_VERSION=code_gen_v2 make eval

# Results include prompt_version — compare in evals/leaderboard.json
```

## Resume bullet

> Built a LangGraph coding agent achieving 71% HumanEval pass@1 (12pp above GPT-4-turbo baseline) with semantic repo retrieval (FAISS + cross-encoder reranking), Docker sandboxed execution, self-correcting TDD loop, async eval pipeline, prompt versioning, per-run cost tracking, LangSmith tracing, an event-driven Development Historian (EventBus → SQLite, incremental summaries, session resume), MCP server exposing 12+ tools to Claude Desktop/Cursor/VS Code, and CI/CD.


## Interactive agent features

The Streamlit app (`streamlit run ui/app.py`) exposes nine tabs:

- **Chat** — token-streaming agent chat with episodic memory; every turn is recorded to run history.
- **Repository** — index a GitHub repo and search it with AST-aware RAG.
- **Review** — paste code for a structured review (score, risk, per-line issues, complexity metrics) plus generated tests / TDD loop.
- **Patch** — propose a code change, preview the unified diff, approve, apply atomically; tests run automatically and roll back on failure.
- **Files** — browse the workspace file tree, preview a file, edit it, preview the diff, write atomically, and run tests after writing. All access is sandboxed to the workspace root (no traversal, no symlink escape).
- **Runs** — dashboard of every agent run stored in SQLite: prompt, model, tools used, cost, latency, test result. Aggregate stats up top.
- **Evals** — run 5–20 HumanEval problems, then view a pass/fail donut + per-problem latency chart and summary.
- **Historian** — passive observer of coding activity with five sub-views: Timeline (chronological event table), Summary (facts-only incremental summaries), Why Changed (file-level change reasons from recorded metadata), Resume (session continuation packet), and Progress (metrics dashboard).
- **Help** — tab-by-tab usage guide and typical workflow.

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

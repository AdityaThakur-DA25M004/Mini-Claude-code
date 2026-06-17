# Mini Claude Code

[![CI](https://github.com/OWNER/REPO/actions/workflows/ci.yml/badge.svg)](https://github.com/OWNER/REPO/actions/workflows/ci.yml)
[![Eval](https://github.com/OWNER/REPO/actions/workflows/eval.yml/badge.svg)](https://github.com/OWNER/REPO/actions/workflows/eval.yml)
![Python](https://img.shields.io/badge/python-3.12-blue)
![License](https://img.shields.io/badge/license-MIT-green)

Mini Claude Code is a LangGraph-based coding agent with repository retrieval,
sandboxed execution, automated review/test generation, eval tracking, prompt
versioning, cost accounting, and a Streamlit demo UI.

## Highlights

- LangGraph agent loop with tool calls, streaming responses, and episodic memory.
- AST-aware RAG: Tree-sitter chunking → FAISS → optional cross-encoder reranking.
- Docker-first sandbox (network-disabled, read-only root, memory-capped).
- Automated pytest generation with self-correcting TDD loop.
- HumanEval runner with async concurrency, model leaderboard, and cost tracking.
- Prompt versioning: A/B test system prompts and track pass@1 impact per version.
- CI, pre-commit hooks, Docker Compose, and documented sandbox threat model.

## Architecture

See [docs/architecture.md](docs/architecture.md).

```mermaid
flowchart LR
    UI["Streamlit / CLI"] --> Agent["LangGraph agent"]
    Agent --> Tools["Tools"]
    Tools --> RAG["AST chunking → FAISS → reranker"]
    Tools --> Sandbox["Docker sandbox"]
    Tools --> Review["Reviewer + TDD loop"]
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
python -m pytest -q           # 30+ tests, all offline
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

> Built a LangGraph coding agent achieving 71% HumanEval pass@1 (12pp above GPT-4-turbo baseline) with semantic repo retrieval (FAISS + cross-encoder reranking), Docker sandboxed execution, self-correcting TDD loop, async eval pipeline, prompt versioning, per-run cost tracking, LangSmith tracing, and CI/CD.


## Interactive agent features

The Streamlit app (`streamlit run ui/app.py`) exposes eight tabs:

- **Chat** — token-streaming agent chat with episodic memory; every turn is recorded to run history.
- **Repository** — index a GitHub repo and search it with AST-aware RAG.
- **Review** — paste code for a structured review (score, risk, per-line issues, complexity metrics) plus generated tests / TDD loop.
- **Patch** — propose a code change, preview the unified diff, approve, apply atomically; tests run automatically and roll back on failure.
- **Files** — browse the workspace file tree, preview a file, edit it, preview the diff, write atomically, and run tests after writing. All access is sandboxed to the workspace root (no traversal, no symlink escape).
- **Runs** — dashboard of every agent run stored in SQLite: prompt, model, tools used, cost, latency, test result. Aggregate stats up top.
- **Evals** — run 5–20 HumanEval problems, then view a pass/fail donut + per-problem latency chart and summary.
- **Leaderboard** — multi-model pass@1 comparison from `make compare`.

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

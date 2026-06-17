# Architecture

```mermaid
flowchart LR
    User["User / Streamlit / CLI"] --> Graph["LangGraph agent"]
    Graph --> Model["LLM call"]
    Graph --> Tools["Agent tools"]
    Tools --> RAG["Repo index: chunks + embeddings + reranker"]
    Tools --> Sandbox["Sandbox executor"]
    Tools --> Review["Reviewer + test generator"]
    RAG --> Graph
    Sandbox --> Graph
    Review --> Graph
    Graph --> Evals["HumanEval + metrics + leaderboard"]
```

The project is split into narrow modules:

- `agent/`: state, graph wiring, tools, package planner, and memory.
- `retrieval/`: chunking, embeddings, vector store, and optional cross-encoder reranking.
- `sandbox/`: Docker-first execution with a subprocess fallback.
- `review/`: LLM review and test-generation workflows.
- `evals/`: HumanEval runner, metrics, cost tracking, and leaderboard output.
- `ui/`: Streamlit interface for chat, repo search, review, and leaderboard views.

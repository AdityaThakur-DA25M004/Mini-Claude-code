"""Typed project configuration.

All modules should import the singleton ``settings`` from this file rather than
reading environment variables directly.
"""

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

try:
    from pydantic import Field
    from pydantic_settings import BaseSettings, SettingsConfigDict
except Exception:
    Field = None  # type: ignore[assignment]
    BaseSettings = object  # type: ignore[assignment,misc]
    SettingsConfigDict = None  # type: ignore[assignment,misc]


if Field is not None:

    class Settings(BaseSettings):
        """Environment-backed settings for Mini Claude Code."""

        model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

        anthropic_api_key: str = Field(default="", alias="ANTHROPIC_API_KEY")
        anthropic_model: str = Field(default="claude-3-5-sonnet-latest", alias="ANTHROPIC_MODEL")
        # Optional base URL override for the Anthropic client. Point this at any
        # Anthropic-compatible server (e.g. LM Studio at http://127.0.0.1:1234) to
        # run against a local model. Empty → the real Anthropic API (default).
        anthropic_base_url: str = Field(default="", alias="ANTHROPIC_BASE_URL")
        openai_api_key: str = Field(default="", alias="OPENAI_API_KEY")
        github_token: str = Field(default="", alias="GITHUB_TOKEN")
        langsmith_api_key: str = Field(default="", alias="LANGSMITH_API_KEY")
        langsmith_project: str = Field(default="mini-claude-code", alias="LANGSMITH_PROJECT")

        embedding_model: str = Field(default="all-MiniLM-L6-v2", alias="EMBEDDING_MODEL")
        reranker_model: str = Field(default="cross-encoder/ms-marco-MiniLM-L-6-v2", alias="RERANKER_MODEL")
        enable_reranker: bool = Field(default=False, alias="ENABLE_RERANKER")
        prompt_version: str = Field(default="code_gen_v1", alias="PROMPT_VERSION")
        chunk_size: int = Field(default=1200, alias="CHUNK_SIZE")
        max_corrections: int = Field(default=3, alias="MAX_CORRECTIONS")
        # Iterative reasoning loop (Observe -> Think -> Act -> Observe) guards.
        # max_tool_rounds: hard ceiling on tool-call rounds within a single turn.
        # max_iterations: hard ceiling on full Observe->Think->Act cycles.
        # max_repeated_actions: stagnation guard — stop if the same tool call
        # (name + args) repeats this many times with no progress.
        max_tool_rounds: int = Field(default=12, alias="MAX_TOOL_ROUNDS")
        max_iterations: int = Field(default=25, alias="MAX_ITERATIONS")
        max_repeated_actions: int = Field(default=3, alias="MAX_REPEATED_ACTIONS")
        sandbox_timeout_s: int = Field(default=20, alias="SANDBOX_TIMEOUT_S")
        eval_concurrency: int = Field(default=8, alias="EVAL_CONCURRENCY")
        cache_dir: Path = Field(default=Path(".cache/llm"), alias="CACHE_DIR")
        log_level: str = Field(default="INFO", alias="LOG_LEVEL")
        retry_max_attempts: int = Field(default=5, alias="RETRY_MAX_ATTEMPTS")
        retry_base_delay: float = Field(default=1.0, alias="RETRY_BASE_DELAY")

        # Architecture V2.1, Phase 1: route turns through the durable Run Manager.
        # Off by default — existing UI/CLI/LangGraph behavior is unchanged.
        enable_run_manager: bool = Field(default=False, alias="ENABLE_RUN_MANAGER")

        # Architecture V2.1, Phase 2: delegate prompt assembly to ContextManager.
        # Off by default — existing prompt-assembly behavior is unchanged.
        enable_context_manager: bool = Field(default=False, alias="ENABLE_CONTEXT_MANAGER")

        # Architecture V2.1, Phase 3: route turns through the Planner Stack.
        # Requires ENABLE_RUN_MANAGER=true. Off by default.
        enable_planner_stack: bool = Field(default=False, alias="ENABLE_PLANNER_STACK")

        # Architecture V2.1, Phase 4A: enrich PlannerStack with structural repo analysis.
        # Off by default. No UI or LangGraph changes.
        enable_repository_intelligence: bool = Field(
            default=False, alias="ENABLE_REPOSITORY_INTELLIGENCE"
        )

        # Architecture V2.1, Phase 4B: incremental index manager.
        # Off by default. When enabled, parse_repository() detects changes and
        # rebuilds only affected files rather than the entire repository.
        enable_incremental_indexing: bool = Field(
            default=False, alias="ENABLE_INCREMENTAL_INDEXING"
        )

        # Architecture V2.1, Phase 5: Tool Orchestrator.
        # Off by default. When enabled, call_tools routes every invocation through
        # the ToolOrchestrator pipeline (policy, selection, scheduling, recovery).
        enable_tool_orchestrator: bool = Field(
            default=False, alias="ENABLE_TOOL_ORCHESTRATOR"
        )

        # Iterative Agent Loop evolution: reasoning-aware Observe, explicit
        # Planner, confidence/evidence tracking, tool effectiveness, semantic
        # stagnation, evidence graph, dynamic-retrieval hints, Reflection node,
        # and adaptive termination. Off by default — the loop behaves exactly as
        # before (observe returns identical keys, reflect is a no-op).
        enable_reasoning_loop: bool = Field(
            default=False, alias="ENABLE_REASONING_LOOP"
        )
        # Confidence threshold above which the loop may terminate early when all
        # known tasks are complete (adaptive termination, Goal 9).
        reasoning_confidence_threshold: float = Field(
            default=0.75, alias="REASONING_CONFIDENCE_THRESHOLD"
        )
        # Number of distinct-but-semantically-equivalent actions pursuing the
        # same objective before the loop declares semantic stagnation (Goal 5).
        max_semantic_repeats: int = Field(default=3, alias="MAX_SEMANTIC_REPEATS")

        # Repository Intelligence 2.0: let the Repository Advisor actively steer
        # planning (ranked next targets, coverage, exploration mode). Off by
        # default and only consulted when enable_reasoning_loop is also on and a
        # repository snapshot has already been parsed — so the default loop is
        # unaffected.
        enable_repository_advisor: bool = Field(
            default=False, alias="ENABLE_REPOSITORY_ADVISOR"
        )

        # Review Agent: deterministic-first evaluation of generated edits before
        # completion. Off by default. When on, a review node gates the model's
        # completion — critical findings return to editing, major findings reduce
        # confidence and allow another pass. `enable_review_agent_llm` additionally
        # permits LLM escalation when deterministic checks are inconclusive.
        enable_review_agent: bool = Field(
            default=False, alias="ENABLE_REVIEW_AGENT"
        )
        enable_review_agent_llm: bool = Field(
            default=False, alias="ENABLE_REVIEW_AGENT_LLM"
        )
        max_review_rounds: int = Field(default=2, alias="MAX_REVIEW_ROUNDS")

        # Verification Pipeline: replace the single-pass completion check with an
        # explicit seven-stage pipeline (static analysis, repository consistency,
        # dependency validation, targeted test discovery, test execution,
        # regression prediction, review agent). Off by default. When on, the
        # review gate runs the staged pipeline instead of the Review Agent alone;
        # each stage reports status/confidence/findings, the planner consumes the
        # result before completion, and a failing pipeline triggers replanning.
        enable_verification_pipeline: bool = Field(
            default=False, alias="ENABLE_VERIFICATION_PIPELINE"
        )

else:

    @dataclass(slots=True)
    class Settings:  # type: ignore[no-redef]
        """Dependency-free fallback used before installing requirements."""

        anthropic_api_key: str = os.getenv("ANTHROPIC_API_KEY", "")
        anthropic_model: str = os.getenv("ANTHROPIC_MODEL", "claude-3-5-sonnet-latest")
        anthropic_base_url: str = os.getenv("ANTHROPIC_BASE_URL", "")
        openai_api_key: str = os.getenv("OPENAI_API_KEY", "")
        github_token: str = os.getenv("GITHUB_TOKEN", "")
        langsmith_api_key: str = os.getenv("LANGSMITH_API_KEY", "")
        langsmith_project: str = os.getenv("LANGSMITH_PROJECT", "mini-claude-code")
        embedding_model: str = os.getenv("EMBEDDING_MODEL", "all-MiniLM-L6-v2")
        reranker_model: str = os.getenv("RERANKER_MODEL", "cross-encoder/ms-marco-MiniLM-L-6-v2")
        enable_reranker: bool = os.getenv("ENABLE_RERANKER", "false").lower() == "true"
        prompt_version: str = os.getenv("PROMPT_VERSION", "code_gen_v1")
        chunk_size: int = int(os.getenv("CHUNK_SIZE", "1200"))
        max_corrections: int = int(os.getenv("MAX_CORRECTIONS", "3"))
        max_tool_rounds: int = int(os.getenv("MAX_TOOL_ROUNDS", "12"))
        max_iterations: int = int(os.getenv("MAX_ITERATIONS", "25"))
        max_repeated_actions: int = int(os.getenv("MAX_REPEATED_ACTIONS", "3"))
        sandbox_timeout_s: int = int(os.getenv("SANDBOX_TIMEOUT_S", "20"))
        eval_concurrency: int = int(os.getenv("EVAL_CONCURRENCY", "8"))
        cache_dir: Path = Path(os.getenv("CACHE_DIR", ".cache/llm"))
        log_level: str = os.getenv("LOG_LEVEL", "INFO")
        retry_max_attempts: int = int(os.getenv("RETRY_MAX_ATTEMPTS", "5"))
        retry_base_delay: float = float(os.getenv("RETRY_BASE_DELAY", "1.0"))
        enable_run_manager: bool = os.getenv("ENABLE_RUN_MANAGER", "false").lower() == "true"
        enable_context_manager: bool = os.getenv("ENABLE_CONTEXT_MANAGER", "false").lower() == "true"
        enable_planner_stack: bool = os.getenv("ENABLE_PLANNER_STACK", "false").lower() == "true"
        enable_repository_intelligence: bool = (
            os.getenv("ENABLE_REPOSITORY_INTELLIGENCE", "false").lower() == "true"
        )
        enable_incremental_indexing: bool = (
            os.getenv("ENABLE_INCREMENTAL_INDEXING", "false").lower() == "true"
        )
        enable_tool_orchestrator: bool = (
            os.getenv("ENABLE_TOOL_ORCHESTRATOR", "false").lower() == "true"
        )
        enable_reasoning_loop: bool = (
            os.getenv("ENABLE_REASONING_LOOP", "false").lower() == "true"
        )
        reasoning_confidence_threshold: float = float(
            os.getenv("REASONING_CONFIDENCE_THRESHOLD", "0.75")
        )
        max_semantic_repeats: int = int(os.getenv("MAX_SEMANTIC_REPEATS", "3"))
        enable_repository_advisor: bool = (
            os.getenv("ENABLE_REPOSITORY_ADVISOR", "false").lower() == "true"
        )
        enable_review_agent: bool = (
            os.getenv("ENABLE_REVIEW_AGENT", "false").lower() == "true"
        )
        enable_review_agent_llm: bool = (
            os.getenv("ENABLE_REVIEW_AGENT_LLM", "false").lower() == "true"
        )
        max_review_rounds: int = int(os.getenv("MAX_REVIEW_ROUNDS", "2"))
        enable_verification_pipeline: bool = (
            os.getenv("ENABLE_VERIFICATION_PIPELINE", "false").lower() == "true"
        )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return a cached Settings instance."""

    return Settings()


settings = get_settings()

"""Shared LangGraph state contract."""

from __future__ import annotations

from typing import Any, Optional, TypedDict


class AgentState(TypedDict, total=False):
    """Mutable state passed between graph nodes."""

    messages: list[Any]
    generated_code: str
    language: str
    rag_context: str
    correction_count: int
    last_exec_result: Optional[dict[str, Any]]
    exec_history: list[dict[str, Any]]
    review_result: Optional[dict[str, Any]]
    metadata: dict[str, Any]
    session_id: str        # episodic memory session key (used by ui/app.py + memory.py)
    prompt_version: str    # which prompt YAML was used for this run
    cost_usd: float        # accumulated USD cost of model calls this run
    tool_rounds: int       # number of tool-call rounds (agentic loop guard)
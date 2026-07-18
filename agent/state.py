"""Shared LangGraph state contract."""

from __future__ import annotations

from typing import Any, TypedDict


class AgentState(TypedDict, total=False):
    """Mutable state passed between graph nodes."""

    messages: list[Any]
    generated_code: str
    language: str
    rag_context: str
    correction_count: int
    model_call_error: bool  # last call_model failed (e.g. invalid tool call) → retry, don't finalize
    last_exec_result: dict[str, Any] | None
    exec_history: list[dict[str, Any]]
    review_result: dict[str, Any] | None
    metadata: dict[str, Any]
    session_id: str        # episodic memory session key (used by ui/app.py + memory.py)
    prompt_version: str    # which prompt YAML was used for this run
    cost_usd: float        # accumulated USD cost of model calls this run
    tool_rounds: int       # number of tool-call rounds (agentic loop guard)

    # ── Iterative reasoning loop (Observe -> Think -> Act -> Observe) ──────────
    iterations: int              # completed Observe->Think->Act cycles this turn
    plan: dict[str, Any]         # incremental plan: goal + accumulated steps
    observations: list[dict[str, Any]]  # structured record of tool observations
    action_signatures: list[str]  # recent tool-call signatures (stagnation guard)
    stop_reason: str             # why the loop terminated (for observability)
    finished: bool               # explicit terminal flag set by the loop
    _observed_message_count: int  # internal: messages already folded into observations

    # ── Reasoning loop (agent/reasoning; gated by enable_reasoning_loop) ───────
    # All optional and populated only when the reasoning loop is enabled, so the
    # default graph behavior is unchanged.
    reasoning: dict[str, Any]        # latest intelligent-observation analysis (Goal 1)
    confidence: dict[str, Any]       # overall/per-task confidence + trend (Goal 3)
    evidence: dict[str, Any]         # collected vs missing evidence (Goal 3)
    task_graph: dict[str, Any]       # explicit planner task graph (Goal 2)
    tool_effectiveness: dict[str, Any]  # per-tool usefulness/latency/failures (Goal 4)
    evidence_graph: dict[str, Any]   # explored files/symbols + relations (Goal 6)
    reflection: dict[str, Any]       # strategy-evaluation output (Goal 8)
    retrieval_hints: list[dict[str, Any]]  # gap-driven retrieval suggestions (Goal 7)
    reasoning_trace: list[dict[str, Any]]  # per-iteration telemetry snapshots (Goal 10)
    semantic_keys: list[str]         # normalized strategy keys for semantic stagnation (Goal 5)

    # ── Repository Intelligence 2.0 (gated by enable_repository_advisor) ───────
    # Populated only when the Repository Advisor is enabled AND a snapshot exists.
    repo_recommendations: list[dict[str, Any]]  # ranked next targets from the advisor
    repo_coverage: dict[str, Any]               # repository/subsystem coverage + sufficiency

    # ── Review Agent (gated by enable_review_agent) ───────────────────────────
    # Populated only when the Review Agent gates completion.
    review_report: dict[str, Any]               # full structured review report
    review_findings: list[dict[str, Any]]       # findings (severity/confidence/explanation/...)
    review_decision: str                        # return_to_editing | iterate | accept
    review_rounds: int                          # review passes this turn (bounds re-edits)

    # ── Verification Pipeline (gated by enable_verification_pipeline) ──────────
    # Populated only when the staged pipeline gates completion.
    verification_report: dict[str, Any]         # full staged report (stages + decision)
    verification_stages: list[dict[str, Any]]   # per-stage status/confidence/findings
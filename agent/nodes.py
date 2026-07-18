"""LangGraph node functions with telemetry spans."""

from __future__ import annotations

from typing import Any

from agent.agent_tools import TOOLS
from agent.state import AgentState
from config import settings
from utils.logger import get_logger
from utils.retry import retry_api
from utils.telemetry import span

logger = get_logger(__name__)


def _message_content(message: Any) -> str:
    if isinstance(message, dict):
        return str(message.get("content", ""))
    return str(getattr(message, "content", message))


CHAT_SYSTEM = (
    "You are a coding agent with tools to inspect AND modify code:\n"
    "  - retrieve_context: semantic search over indexed repos\n"
    "  - read_file / list_repo_files: read indexed repository files\n"
    "  - write_and_test: write a file in a workspace and run tests (auto-rolls "
    "back if tests fail) — use this to make changes SAFELY\n"
    "  - run_tests: run the pytest suite in a workspace\n"
    "  - review_code: get a structured review of a snippet\n"
    "  - index_repo: clone+index a GitHub repo\n"
    "  - review_pr: review a GitHub PR (preview only)\n\n"
    "You operate as an ITERATIVE reasoning loop: Observe -> Think -> Act -> "
    "Observe. On each turn you observe the latest tool results, think about what "
    "they mean for the goal, act by calling the next tool, and observe again. "
    "Plan INCREMENTALLY — do not commit to a full plan up front; refine it as "
    "each tool output teaches you something. Inspect every tool result before "
    "deciding the next step: if it changes your plan, adjust and pick a different "
    "tool. TERMINATE by replying WITHOUT any tool call as soon as you are "
    "confident the goal is met (or you are genuinely blocked) — do not keep "
    "calling tools once you can answer.\n\n"
    "CRITICAL behavior rules:\n"
    "1. When a task needs information or an action, CALL the tool immediately. "
    "Do NOT ask permission or say 'I could' / 'would you like me to' — just act.\n"
    "2. For multi-step tasks, CHAIN tools one observation at a time: e.g. "
    "read_file → propose an edit → write_and_test → if tests fail, read the "
    "output and fix → repeat. Keep going until the task is done or you are "
    "blocked, then stop and answer.\n"
    "3. Prefer write_and_test over describing changes — make the change and let "
    "the tests verify it. If write_and_test reports rolled_back=true, the tests "
    "failed; inspect the output and try a corrected edit.\n"
    "4. Base answers strictly on tool results. Never invent file contents. If a "
    "file is not in the repo, say so plainly.\n"
    "5. Do not print raw file dumps unless asked; summarize.\n"
    "6. Never post to GitHub or take irreversible actions autonomously — those "
    "go through the UI with user confirmation."
)


def _ensure_system(messages: list) -> list:
    """Prepend the chat system prompt as a proper SystemMessage.

    LangChain's ChatAnthropic is picky about system messages — a dict with
    role="system" can be silently dropped by some versions. Using a real
    SystemMessage object is the reliable form. We also leave any existing
    system message in place.
    """
    try:
        from langchain_core.messages import SystemMessage
    except Exception:
        # No LangChain available — fall back to dict form
        for m in messages:
            role = m.get("role") if isinstance(m, dict) else getattr(m, "type", "")
            if role == "system":
                return messages
        return [{"role": "system", "content": CHAT_SYSTEM}, *messages]

    has_system = False
    for m in messages:
        role = m.get("role") if isinstance(m, dict) else getattr(m, "type", "")
        if role == "system":
            has_system = True
            break
    if has_system:
        return messages
    return [SystemMessage(content=CHAT_SYSTEM), *messages]


def _reasoning_guidance(state: AgentState) -> str:
    """Build transient steering text from the reasoning state (Goals 2, 4, 7).

    Surfaces the planner's next objective, gap-driven retrieval hints, and
    low-value tools to avoid. Returned as text to inject as a per-call system
    message — it is NOT persisted to ``messages``, so history stays clean and the
    behavior is identical when the reasoning loop is disabled (empty string).
    """
    if not getattr(settings, "enable_reasoning_loop", False):
        return ""
    parts: list[str] = []
    next_obj = (state.get("task_graph", {}) or {}).get("next_objective")
    if next_obj:
        parts.append(f"Current objective: {next_obj}")
    hints = state.get("retrieval_hints", []) or []
    if hints:
        try:
            from agent.reasoning import retrieval as retrieval_mod

            text = retrieval_mod.render_hint_text(hints)
            if text:
                parts.append(text)
        except Exception:  # pragma: no cover - defensive
            pass
    try:
        from agent.reasoning import effectiveness as effectiveness_mod

        low = effectiveness_mod.low_value_tools(state.get("tool_effectiveness", {}) or {})
        if low:
            parts.append(f"Avoid these low-value tools this run: {', '.join(low)}.")
    except Exception:  # pragma: no cover - defensive
        pass

    # Repository Intelligence 2.0: surface the advisor's top ranked targets and
    # coverage so the model explores structurally, not by guesswork. Present only
    # when the advisor populated state; naturally absent otherwise.
    recs = state.get("repo_recommendations", []) or []
    if recs:
        top = "; ".join(
            f"{r.get('kind')} {r.get('target')} ({float(r.get('confidence', 0.0)):.2f})"
            for r in recs[:4]
        )
        parts.append(f"Repository advisor suggests exploring next: {top}.")
    cov = state.get("repo_coverage", {}) or {}
    if cov:
        parts.append(
            f"Repository coverage ~{float(cov.get('repository_coverage', 0.0)):.0%}"
            + (" (understanding sufficient)." if cov.get("understanding_sufficient") else ".")
        )
    return "\n".join(parts)


def _review_guidance(state: AgentState) -> str:
    """Transient steering from unresolved Review Agent findings.

    When the Review Agent routed control back to editing, tell the model exactly
    what to fix (critical + major findings). Empty when the review agent is off or
    the last review accepted — so it never changes default behavior.
    """
    if not (
        getattr(settings, "enable_review_agent", False)
        or getattr(settings, "enable_verification_pipeline", False)
    ):
        return ""
    decision = state.get("review_decision")
    if decision not in ("return_to_editing", "iterate"):
        return ""
    findings = state.get("review_findings", []) or []
    serious = [f for f in findings if f.get("severity") in ("critical", "major")]
    if not serious:
        return ""
    lines = ["Review Agent found issues to resolve BEFORE you finish:"]
    for f in serious[:5]:
        files = ", ".join(f.get("affected_files", []) or []) or "—"
        fix = f.get("suggested_fix", "")
        lines.append(
            f"  - [{str(f.get('severity', '')).upper()}] {f.get('explanation', '')}"
            f" (files: {files})" + (f" → {fix}" if fix else "")
        )
    return "\n".join(lines)


def _apply_reasoning_guidance(state: AgentState, messages: list) -> list:
    """Prepend a transient guidance system message (reasoning + review)."""
    guidance = "\n".join(g for g in (_reasoning_guidance(state), _review_guidance(state)) if g)
    if not guidance:
        return messages
    try:
        from langchain_core.messages import SystemMessage

        return [SystemMessage(content=guidance), *messages]
    except Exception:
        return [{"role": "system", "content": guidance}, *messages]


@span("call_model")
@retry_api()
def call_model(state: AgentState) -> dict[str, Any]:
    """Call the chat model, or return a deterministic fallback without an API key."""
    messages = state.get("messages", [])
    logger.info("node_call_model", messages=len(messages))
    last = _message_content(messages[-1]) if messages else ""

    if not settings.anthropic_api_key:
        response = f"API key is not configured. I can still draft locally. Task: {last}"
        return {"messages": [*messages, {"role": "assistant", "content": response}]}

    try:
        from langchain_anthropic import ChatAnthropic

        model_kwargs: dict[str, Any] = {
            "model": settings.anthropic_model,
            "api_key": settings.anthropic_api_key,
            "streaming": True,     # enables token streaming via graph.stream(stream_mode="messages")
            "max_tokens": 8096,    # prevents Haiku from truncating large tool call responses
        }
        # Point at any Anthropic-compatible server (e.g. LM Studio) when set.
        base_url = getattr(settings, "anthropic_base_url", "")
        if base_url:
            model_kwargs["base_url"] = base_url
        model = ChatAnthropic(**model_kwargs)
        model_input = _apply_reasoning_guidance(state, _ensure_system(messages))
        model_response = model.bind_tools(TOOLS).invoke(model_input)
        try:
            from utils.cost import cost_from_response
            turn_cost = cost_from_response(settings.anthropic_model, model_response)
            prev = state.get("cost_usd", 0.0) or 0.0
            return {
                "messages": [*messages, model_response],
                "cost_usd": prev + turn_cost,
                "model_call_error": False,  # clear any prior failure flag on success
            }
        except Exception:
            return {"messages": [*messages, model_response], "model_call_error": False}
    except Exception as exc:
        # A failed model call (e.g. a flaky model that "Failed to generate a valid
        # tool call") appends a no-tool-call message. Without the flag below the
        # router cannot distinguish this from a clean final answer and would
        # finalize the run as "model_finished" after a single attempt. The flag
        # lets should_continue retry (bounded by max_corrections).
        logger.error("model_call_failed", error=str(exc))
        count = state.get("correction_count", 0) + 1
        return {
            "messages": [*messages, {"role": "assistant", "content": f"Model call failed: {exc}"}],
            "correction_count": count,
            "model_call_error": True,
        }


@span("call_tools")
def call_tools(state: AgentState) -> dict[str, Any]:
    """Execute tool calls requested by the latest model response."""
    logger.info("node_call_tools")
    messages = state.get("messages", [])
    last = messages[-1] if messages else None
    tool_calls = getattr(last, "tool_calls", []) if last is not None else []
    if not tool_calls:
        return {}

    by_name = {(getattr(t, "name", None) or getattr(t, "__name__", "unknown")): t for t in TOOLS}
    new_messages = list(messages)
    for call in tool_calls:
        name = call.get("name")
        args = call.get("args", {})
        call_id = call.get("id", "")
        logger.info("tool_dispatch", tool=name)

        if settings.enable_tool_orchestrator:
            # Route through the Tool Orchestrator when the flag is on.
            # Falls back to direct dispatch for unregistered tools.
            from agent.tools.orchestrator import get_tool_orchestrator  # noqa: PLC0415

            orchestrator = get_tool_orchestrator()
            if orchestrator.get_registry().lookup_by_name(name) is not None:
                try:
                    result = orchestrator.execute(name, args, correlation_id=call_id)
                except Exception as exc:
                    logger.error("tool_orchestrator_failed", tool=name, error=str(exc))
                    result = f"Error executing tool '{name}': {exc}"
            elif name not in by_name:
                logger.warning("tool_unknown", tool=name, available=list(by_name))
                result = f"Error: unknown tool '{name}'. Available tools: {', '.join(map(str, by_name))}"
            else:
                try:
                    tool_fn = by_name[name]
                    result = (
                        tool_fn.invoke(args) if hasattr(tool_fn, "invoke") else tool_fn(**args)
                    )
                except Exception as exc:
                    logger.error("tool_failed", tool=name, error=str(exc))
                    result = f"Error executing tool '{name}': {exc}"
        elif name not in by_name:
            # Model hallucinated a tool name — return an error result instead of crashing
            logger.warning("tool_unknown", tool=name, available=list(by_name))
            result = f"Error: unknown tool '{name}'. Available tools: {', '.join(map(str, by_name))}"
        else:
            try:
                tool_fn = by_name[name]
                result = (
                    tool_fn.invoke(args) if hasattr(tool_fn, "invoke") else tool_fn(**args)
                )
            except Exception as exc:
                # One failing tool must not crash the whole graph
                logger.error("tool_failed", tool=name, error=str(exc))
                result = f"Error executing tool '{name}': {exc}"

        # Report real tool activity to the Run Manager so its state machine tracks
        # actual Editing/Testing phases (not just a start/end bracket). Flag-gated
        # and fully defensive — never let lifecycle tracking break a tool round.
        if settings.enable_run_manager:
            try:
                from agent.run_manager.active_run import report_tool_activity

                report_tool_activity(str(name), str(result))
            except Exception as exc:  # pragma: no cover - defensive
                logger.warning("run_phase_report_failed", tool=name, error=str(exc))

        # Use a proper ToolMessage with tool_call_id so the Anthropic API accepts
        # the follow-up turn; fall back to a dict when langchain isn't installed.
        try:
            from langchain_core.messages import ToolMessage

            new_messages.append(
                ToolMessage(content=str(result), name=name, tool_call_id=call_id)
            )
        except ImportError:
            new_messages.append(
                {"role": "tool", "name": name, "tool_call_id": call_id, "content": str(result)}
            )
    return {"messages": new_messages,
            "tool_rounds": state.get("tool_rounds", 0) + 1}


def should_continue(state: AgentState) -> str:
    """Route to tools when the model requested tools, otherwise end (or retry).

    Stop conditions guard against infinite agentic loops:
      - correction_count cap (existing, for self-correction retries)
      - tool_rounds cap (new, for read→edit→test chaining)

    A *failed* model call (``model_call_error``) is retried rather than treated as
    a finished answer — bounded by the correction cap above, so a transient
    "failed to generate a valid tool call" no longer ends the run after one try
    (and, on exhaustion, stops as ``max_corrections`` rather than ``model_finished``).
    """
    if state.get("correction_count", 0) >= settings.max_corrections:
        return "end"
    # Hard ceiling on tool-call rounds in a single turn (agentic loop guard)
    max_rounds = getattr(settings, "max_tool_rounds", 12)
    if state.get("tool_rounds", 0) >= max_rounds:
        logger.warning("tool_rounds_exceeded", rounds=state.get("tool_rounds"))
        return "end"
    messages = state.get("messages", [])
    last = messages[-1] if messages else None
    if getattr(last, "tool_calls", None):
        return "tools"
    # Retry a transient model failure instead of finalizing on it. We are past the
    # correction cap check above, so retries are bounded (<= max_corrections).
    if state.get("model_call_error"):
        logger.warning("model_call_retry", corrections=state.get("correction_count", 0))
        return "retry"
    return "end"
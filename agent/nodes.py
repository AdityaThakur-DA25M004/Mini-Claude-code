"""LangGraph node functions with telemetry spans."""

from __future__ import annotations

from typing import Any

from config import settings
from utils.logger import get_logger
from utils.retry import retry_api
from utils.telemetry import span

from agent.state import AgentState
from agent.tools import TOOLS

logger = get_logger(__name__)


def _message_content(message: Any) -> str:
    if isinstance(message, dict):
        return str(message.get("content", ""))
    return str(getattr(message, "content", message))


CHAT_SYSTEM = (
    "You are a coding assistant with access to tools for inspecting an indexed "
    "code repository: retrieve_context (semantic search), read_file, and "
    "list_repo_files.\n\n"
    "CRITICAL behavior rules:\n"
    "1. When a question needs repository contents you do not already have, CALL "
    "the appropriate tool immediately. Do NOT ask the user for permission and do "
    "NOT say 'I could' or 'would you like me to' — just call the tool.\n"
    "2. To see what files exist, call list_repo_files (optionally with a repo "
    "slug or subdirectory). To read a file, call read_file with "
    "'<owner>__<name>/relative/path'. To find relevant code, call retrieve_context.\n"
    "3. If the first tool result is insufficient, call more tools. Only answer "
    "once you have the information needed.\n"
    "4. Base answers strictly on tool results and provided context. Never invent "
    "file contents. If a file truly is not in the repo, say so plainly.\n"
    "5. Do not print raw file dumps unless asked; summarize unless the user wants "
    "the literal contents."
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

        model = ChatAnthropic(
            model=settings.anthropic_model,
            api_key=settings.anthropic_api_key,
            streaming=True,        # enables token streaming via graph.stream(stream_mode="messages")
        )
        response = model.bind_tools(TOOLS).invoke(_ensure_system(messages))
        try:
            from utils.cost import cost_from_response
            turn_cost = cost_from_response(settings.anthropic_model, response)
            prev = state.get("cost_usd", 0.0) or 0.0
            return {"messages": [*messages, response], "cost_usd": prev + turn_cost}
        except Exception:
            return {"messages": [*messages, response]}
    except Exception as exc:
        logger.error("model_call_failed", error=str(exc))
        count = state.get("correction_count", 0) + 1
        return {
            "messages": [*messages, {"role": "assistant", "content": f"Model call failed: {exc}"}],
            "correction_count": count,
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

        if name not in by_name:
            # Model hallucinated a tool name — return an error result instead of crashing
            logger.warning("tool_unknown", tool=name, available=list(by_name))
            result = f"Error: unknown tool '{name}'. Available tools: {', '.join(by_name)}"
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
    return {"messages": new_messages}


def should_continue(state: AgentState) -> str:
    """Route to tools when the model requested tools, otherwise end."""
    if state.get("correction_count", 0) >= settings.max_corrections:
        return "end"
    messages = state.get("messages", [])
    last = messages[-1] if messages else None
    if getattr(last, "tool_calls", None):
        return "tools"
    return "end"
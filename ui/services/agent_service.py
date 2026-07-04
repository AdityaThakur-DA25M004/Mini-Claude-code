"""Agent chat-turn wrapper over the LangGraph engine + Run Manager bracket.

Extracted from ``ui/app.py``'s ``_run_chat_turn``. The one behavioral change vs.
the monolith is that the V2.1 flags are read from a :class:`FlagSnapshot`
(passed in, defaulting to the current session snapshot) rather than the global
``settings``. Since :func:`ui.services.flags_service.default_flags` mirrors
``settings``, the flags-off path is byte-identical to the original.
"""

from __future__ import annotations

import time
from typing import Any

import streamlit as st

from agent.graph import graph
from config import settings
from ui.components.messages import content as _content
from ui.components.messages import is_assistant_text as _is_assistant_text
from ui.services import flags_service, retrieval_service
from ui.services.flags_service import FlagSnapshot


def run_chat_turn(
    prompt: str,
    use_rag: bool,
    *,
    session_id: str,
    history: Any,
    memory: Any,
    target_placeholder: Any = None,
    scope: list[str] | None = None,
    flags: FlagSnapshot | None = None,
) -> None:
    """Process one chat turn: retrieve, stream/invoke graph, persist clean history.

    scope restricts retrieval to specific repo labels (None = all repos).
    If target_placeholder is given, the assistant response is streamed into it.
    flags selects the V2.1 subsystems for this turn (defaults to the session
    snapshot, which defaults to the .env settings).
    """
    flags = flags or flags_service.current_flags()

    st.session_state.messages.append({"role": "user", "content": prompt})
    memory.append_message(session_id, "user", prompt)

    graph_messages = list(st.session_state.messages)
    rag_status = "skipped"
    if use_rag:
        context_text, rag_status = retrieval_service.retrieve_context(prompt, scope=scope)
        if context_text:
            if flags.enable_context_manager:
                from agent.context import ContextPurpose, get_context_manager
                bundle = get_context_manager().build_context(
                    prompt,
                    purpose=ContextPurpose.Chat,
                    run_id="",
                    session_id=session_id,
                    conversation=list(st.session_state.messages[:-1]),
                    retrieval_text=context_text,
                    retrieval_query=prompt,
                )
                graph_messages[-1] = {"role": "user", "content": bundle.assembled_prompt}
            else:
                graph_messages[-1] = {
                    "role": "user",
                    "content": (
                        "Use the following repository context to answer:\n\n"
                        f"{context_text}\n\n---\n\nQuestion: {prompt}"
                    ),
                }

    t0 = time.perf_counter()
    content = ""
    streamed = False
    result = None

    # The existing graph execution path, factored into a closure so the Run
    # Manager can bracket it when Run Manager is enabled. Streaming shows ONLY the
    # final answer: tool-role messages (raw file dumps) are never accumulated and
    # the accumulator resets whenever a tool result arrives.
    def _engine() -> None:
        nonlocal content, streamed, result
        if target_placeholder is not None and hasattr(graph, "stream"):
            try:
                acc = ""
                saw_any = False
                for chunk, _meta in graph.stream(
                    {"messages": graph_messages, "correction_count": 0},
                    stream_mode="messages",
                ):
                    ctype = getattr(chunk, "type", None)
                    if isinstance(chunk, dict):
                        ctype = chunk.get("role", ctype)

                    if ctype == "tool":
                        acc = ""
                        continue

                    if ctype in ("ai", "assistant", None):
                        piece = _content(chunk)
                        if piece:
                            acc += piece
                            saw_any = True
                            target_placeholder.markdown(acc + " ▌")

                if saw_any and acc.strip():
                    content = acc.strip()
                    target_placeholder.markdown(content)
                    streamed = True
            except Exception:
                content = ""

        if not streamed:
            try:
                result = graph.invoke({"messages": graph_messages, "correction_count": 0})
                returned_messages = result.get("messages", graph_messages)
                for m in reversed(returned_messages):
                    if _is_assistant_text(m):
                        content = _content(m)
                        break
                if not content:
                    content = _content(returned_messages[-1]) if returned_messages else ""
            except Exception as exc:
                content = f"Error: {exc}"
            if target_placeholder is not None:
                target_placeholder.markdown(content or "_(no response)_")

    # Flag off: run the engine directly (behavior unchanged).
    # Planner Stack on: PlannerStack owns transitions (requires Run Manager).
    # Run Manager only: RunManager brackets, DefaultExecutionStrategy.
    if flags.enable_planner_stack and flags.enable_run_manager:
        from agent.planning import get_planner_stack
        from agent.run_manager import get_run_manager

        strategy = get_planner_stack().create_execution_strategy(
            prompt, correlation_id=session_id
        )
        get_run_manager().execute(
            "chat: " + prompt,
            executor=_engine,
            execution_strategy=strategy,
            session_id=session_id,
        )
    elif flags.enable_run_manager:
        from agent.run_manager import get_run_manager

        get_run_manager().execute(
            "chat: " + prompt, executor=_engine, session_id=session_id
        )
    else:
        _engine()

    latency = time.perf_counter() - t0

    # Compute cost. The non-streaming path returns state with cost_usd; the
    # streaming path doesn't expose usage, so estimate from text length.
    from utils.cost import cost_for_tokens
    turn_cost = 0.0
    if not streamed and isinstance(result, dict):
        turn_cost = result.get("cost_usd", 0.0) or 0.0
    if turn_cost == 0.0:
        in_est = sum(len(str(_content(m))) for m in graph_messages) // 4
        out_est = len(content) // 4
        turn_cost = cost_for_tokens(settings.anthropic_model, in_est, out_est)

    st.session_state.messages.append(
        {"role": "assistant", "content": content, "_rag": rag_status}
    )
    memory.append_message(session_id, "assistant", content)
    history.record(
        "chat", prompt, settings.anthropic_model,
        cost_usd=turn_cost,
        latency_s=latency, prompt_version=settings.prompt_version,
        metadata={"rag": rag_status},
    )
    st.session_state.turn_count += 1
    st.session_state.total_latency += latency

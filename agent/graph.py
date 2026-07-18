"""Graph assembly for the coding assistant."""

from __future__ import annotations

import os

from agent.loop import finalize, observe, should_iterate
from agent.nodes import call_model, call_tools, should_continue
from agent.reasoning.reflection import reflect
from agent.review_agent import review_node, review_router
from agent.state import AgentState
from config import settings

if settings.langsmith_api_key:
    os.environ.setdefault("LANGCHAIN_TRACING_V2", "true")
    os.environ.setdefault("LANGCHAIN_API_KEY", settings.langsmith_api_key)
    os.environ.setdefault("LANGCHAIN_PROJECT", settings.langsmith_project)


try:
    from langgraph.graph import END, StateGraph

    # Iterative reasoning loop (Observe -> Think -> Act -> Observe).
    #
    #   model (Think/Act) --should_continue--> tools (Act) --> observe --> reflect
    #        |                                                                  |
    #        | end                                              should_iterate  |
    #        v                                                                  v
    #     finalize <------------------- end -----------------------------  continue -> model
    #        |
    #        v
    #       END
    #
    # The pre-existing ``model`` and ``tools`` nodes are reused unchanged. The
    # loop inserts ``observe`` (fold tool outputs into structured observations +
    # revise the incremental plan + reasoning enrichment), ``reflect``
    # (strategy evaluation — a no-op unless the reasoning loop is enabled),
    # ``review`` (Review Agent — evaluate generated edits before completion; a
    # no-op unless the review agent is enabled), and ``finalize`` (record the
    # stop reason). ``should_iterate`` enforces the iteration/round/stagnation
    # caps (and, when enabled, adaptive termination) before handing control back
    # to the model. When the model answers without a tool call, ``review`` gates
    # completion: a critical finding routes back to ``model`` (return to editing),
    # otherwise the run finalizes.
    builder = StateGraph(AgentState)
    builder.add_node("model", call_model)
    builder.add_node("tools", call_tools)
    builder.add_node("observe", observe)
    builder.add_node("reflect", reflect)
    builder.add_node("review", review_node)
    builder.add_node("finalize", finalize)
    builder.set_entry_point("model")
    builder.add_conditional_edges(
        "model", should_continue, {"tools": "tools", "end": "review", "retry": "model"}
    )
    builder.add_edge("tools", "observe")
    builder.add_edge("observe", "reflect")
    builder.add_conditional_edges(
        "reflect", should_iterate, {"continue": "model", "end": "finalize"}
    )
    builder.add_conditional_edges(
        "review", review_router, {"reedit": "model", "finalize": "finalize"}
    )
    builder.add_edge("finalize", END)
    graph = builder.compile()
except Exception:
    class SimpleGraph:
        """Small fallback that preserves the graph.invoke interface."""

        def invoke(self, state: AgentState, config: object = None) -> AgentState:
            updates = call_model(state)
            return {**state, **updates}  # type: ignore[typeddict-item]

        def stream(self, state: AgentState, config: object = None):
            yield self.invoke(state)

    graph = SimpleGraph()  # type: ignore[assignment]

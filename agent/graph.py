"""Graph assembly for the coding assistant."""

from __future__ import annotations

import os

from agent.nodes import call_model, call_tools, should_continue
from agent.state import AgentState
from config import settings

if settings.langsmith_api_key:
    os.environ.setdefault("LANGCHAIN_TRACING_V2", "true")
    os.environ.setdefault("LANGCHAIN_API_KEY", settings.langsmith_api_key)
    os.environ.setdefault("LANGCHAIN_PROJECT", settings.langsmith_project)


try:
    from langgraph.graph import END, StateGraph

    builder = StateGraph(AgentState)
    builder.add_node("model", call_model)
    builder.add_node("tools", call_tools)
    builder.set_entry_point("model")
    builder.add_conditional_edges("model", should_continue, {"tools": "tools", "end": END})
    builder.add_edge("tools", "model")
    graph = builder.compile()
except Exception:
    class SimpleGraph:
        """Small fallback that preserves the graph.invoke interface."""

        def invoke(self, state: AgentState) -> AgentState:
            updates = call_model(state)
            return {**state, **updates}  # type: ignore[typeddict-item]

        def stream(self, state: AgentState):
            yield self.invoke(state)

    graph = SimpleGraph()  # type: ignore[assignment]

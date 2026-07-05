"""Execution evidence graph (Goal 6).

Tracks what the loop has *explored* and how those artifacts relate, so the
planner can avoid re-reading the same files without new information and can see
what remains unexplored.

Nodes are keyed ``<kind>:<name>`` (e.g. ``file:calc.py``, ``symbol:login``,
``test:test_auth.py``). Edges are ``(src, relation, dst)`` triples. A node moves
into ``explored`` once a tool has yielded information about it.

This is the *execution* evidence graph (what this run learned). It is distinct
from the static repository graphs in :mod:`agent.repository`; those can enrich it
as a future extension point (relate explored symbols via the static call/symbol
graph), which is intentionally left out of the hot path to keep it dependency-free.
"""

from __future__ import annotations

from typing import Any

from agent.reasoning.models import empty_evidence_graph


def _node(kind: str, name: str) -> str:
    return f"{kind}:{name}"


def update(graph: dict[str, Any] | None, analysis: dict[str, Any], *, iteration: int) -> dict[str, Any]:
    """Fold an observation analysis into the evidence graph."""
    src = graph or empty_evidence_graph()
    g: dict[str, Any] = {
        "nodes": dict(src.get("nodes", {})),
        "edges": list(src.get("edges", [])),
        "explored": list(src.get("explored", [])),
    }

    focus = analysis.get("focus", {})
    files = focus.get("files", [])
    symbols = [*focus.get("functions", []), *focus.get("classes", [])]

    def _touch(node_id: str, kind: str, learned: bool) -> None:
        rec = g["nodes"].get(node_id, {"kind": kind, "first_seen": iteration, "hits": 0})
        rec["hits"] = rec.get("hits", 0) + 1
        rec["last_seen"] = iteration
        g["nodes"][node_id] = rec
        if learned and node_id not in g["explored"]:
            g["explored"].append(node_id)

    learned = bool(analysis.get("learned"))
    file_ids = [_node("file", f) for f in files]
    for fid in file_ids:
        _touch(fid, "file", learned)
    for sym in symbols:
        sid = _node("symbol", sym)
        _touch(sid, "symbol", learned)
        # Relate every symbol seen in this observation to every file seen.
        for fid in file_ids:
            edge = [fid, "defines", sid]
            if edge not in g["edges"]:
                g["edges"].append(edge)

    return g


def is_redundant(graph: dict[str, Any], analysis: dict[str, Any]) -> bool:
    """True when the newest observation only revisited already-explored nodes."""
    if analysis.get("learned"):
        return False
    explored = set((graph or {}).get("explored", []))
    focus = analysis.get("focus", {})
    seen = {f"file:{f}" for f in focus.get("files", [])}
    return bool(seen) and seen.issubset(explored)


def explored_set(graph: dict[str, Any] | None) -> set[str]:
    return set((graph or {}).get("explored", []))


def unexplored_nodes(graph: dict[str, Any] | None) -> list[str]:
    """Node ids that have been referenced but not yet yielded information."""
    g = graph or {}
    explored = set(g.get("explored", []))
    return [nid for nid in g.get("nodes", {}) if nid not in explored]

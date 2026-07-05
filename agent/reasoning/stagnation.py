"""Semantic stagnation detection (Goal 5).

The base loop (:func:`agent.loop._stagnating`) compares exact action signatures,
so ``grep login`` → ``grep auth`` → ``grep authentication`` looks like progress.
This module detects *semantic* stagnation: distinct actions that pursue the same
strategy/objective without producing new evidence.

Approach (deterministic, no embeddings): reduce each action to a *strategy key*
— its tool/verb plus a normalized, stop-word-stripped, stemmed token set of its
arguments. Near-synonyms collapse via a small domain synonym map. When the last
``limit`` rounds share a strategy key *and* none produced new evidence, we are
semantically stuck.
"""

from __future__ import annotations

import re
from typing import Any

# Words that carry no strategy signal.
_STOP = frozenset(
    {"the", "a", "an", "in", "of", "to", "for", "and", "or", "is", "are",
     "file", "code", "function", "class", "def", "py", "find", "search", "look"}
)

# Collapse near-synonymous search targets to one canonical token.
_SYNONYMS = {
    "login": "auth", "signin": "auth", "authentication": "auth", "authenticate": "auth",
    "authorize": "auth", "authorization": "auth", "credential": "auth", "credentials": "auth",
    "password": "auth", "token": "auth", "session": "auth",
    "config": "config", "configuration": "config", "settings": "config", "setting": "config",
    "database": "db", "db": "db", "sql": "db", "query": "db",
    "test": "test", "tests": "test", "pytest": "test", "assert": "test",
}


def _stem(token: str) -> str:
    token = token.lower()
    token = _SYNONYMS.get(token, token)
    # Very light suffix stripping so plurals/gerunds collapse.
    for suffix in ("ing", "ers", "er", "es", "s"):
        if len(token) > len(suffix) + 2 and token.endswith(suffix):
            return _SYNONYMS.get(token[: -len(suffix)], token[: -len(suffix)])
    return token


def strategy_key(tool_calls: list[dict[str, Any]]) -> str:
    """Reduce a set of tool calls to a normalized strategy key."""
    verbs: list[str] = []
    tokens: set[str] = set()
    for call in tool_calls or []:
        name = call.get("name") if isinstance(call, dict) else getattr(call, "name", "")
        args = call.get("args", {}) if isinstance(call, dict) else getattr(call, "args", {})
        verbs.append(str(name or "").lower())
        raw = " ".join(str(v) for v in (args or {}).values())
        for tok in re.split(r"[^A-Za-z0-9]+", raw):
            if not tok:
                continue
            stem = _stem(tok)
            if stem and stem not in _STOP and not stem.isdigit():
                tokens.add(stem)
    verb_key = "+".join(sorted(set(verbs)))
    return f"{verb_key}::{','.join(sorted(tokens))}"


def push(keys: list[str] | None, tool_calls: list[dict[str, Any]], produced_evidence: bool) -> list[str]:
    """Append this round's strategy key, tagged with whether it produced evidence.

    We store ``key|1`` when the round yielded new evidence and ``key|0`` when it
    did not, so :func:`is_semantically_stuck` can require *unproductive* repeats.
    """
    key = strategy_key(tool_calls)
    if not key.strip("+:,"):
        return list(keys or [])
    tag = "1" if produced_evidence else "0"
    return [*(keys or []), f"{key}|{tag}"][-20:]


def is_semantically_stuck(keys: list[str] | None, limit: int) -> bool:
    """True when the last ``limit`` rounds shared a strategy and none progressed."""
    keys = keys or []
    if limit <= 0 or len(keys) < limit:
        return False
    window = keys[-limit:]
    strat = {k.rsplit("|", 1)[0] for k in window}
    productive = any(k.rsplit("|", 1)[1] == "1" for k in window)
    return len(strat) == 1 and next(iter(strat)) != "" and not productive

"""Context bundle cache implementations.

Caching immutable bundles avoids redundant prompt assembly when the inputs
haven't changed (same conversation, retrieval, memory, purpose, and system
prompt).

Cache key components (per spec)
--------------------------------
run_id, purpose, conversation_hash, retrieval_fingerprint,
memory_fingerprint, system_prompt_version

Protocol
--------
ContextCache — the injectable interface

Implementation
--------------
InMemoryContextCache — dict-backed, explicit invalidate/clear
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Protocol, runtime_checkable

from agent.context.models import ContextBundle, ContextPurpose


def build_cache_key(
    run_id: str,
    purpose: ContextPurpose,
    conversation: list[dict[str, Any]],
    retrieval_text: str,
    memory_messages: list[dict[str, str]],
    system_prompt: str,
    user_prompt: str = "",
) -> str:
    """Build a stable SHA-256 cache key from all context-determining inputs."""
    h = hashlib.sha256(usedforsecurity=False)

    h.update(run_id.encode())
    h.update(purpose.value.encode())
    h.update(user_prompt.encode())

    # Conversation: only role + content contribute to the key.
    conv_sig = json.dumps(
        [{"role": m.get("role", ""), "content": m.get("content", "")} for m in conversation],
        sort_keys=True,
    )
    h.update(conv_sig.encode())

    # Retrieval fingerprint: hash of the raw text blob.
    h.update(retrieval_text.encode())

    # Memory fingerprint: role + content of each memory item.
    mem_sig = json.dumps(
        [{"role": m.get("role", ""), "content": m.get("content", "")} for m in memory_messages],
        sort_keys=True,
    )
    h.update(mem_sig.encode())

    # System-prompt version: hash of the full string.
    h.update(system_prompt.encode())

    return h.hexdigest()


@runtime_checkable
class ContextCache(Protocol):
    """Store and retrieve immutable ContextBundles by cache key."""

    def get(self, key: str) -> ContextBundle | None: ...
    def put(self, key: str, bundle: ContextBundle) -> None: ...
    def invalidate(self, key: str) -> None: ...
    def clear(self) -> None: ...


class InMemoryContextCache:
    """Simple dict-backed cache for immutable ContextBundles.

    Thread safety is not required for Phase 2 (single-threaded UI). If the
    ContextManager is later called from multiple threads, wrap in a lock.
    """

    def __init__(self) -> None:
        self._store: dict[str, ContextBundle] = {}

    def get(self, key: str) -> ContextBundle | None:
        return self._store.get(key)

    def put(self, key: str, bundle: ContextBundle) -> None:
        self._store[key] = bundle

    def invalidate(self, key: str) -> None:
        self._store.pop(key, None)

    def clear(self) -> None:
        self._store.clear()

    def __len__(self) -> int:
        return len(self._store)

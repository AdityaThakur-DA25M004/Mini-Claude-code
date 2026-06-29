"""Provenance utilities for the Context Manager.

Every :class:`~agent.context.models.ContextItem` already carries provenance
fields (source_type, source_id, score, origin, timestamp, retrieval_query,
memory_id). This module provides:

- :class:`ProvenanceEntry` — a compact diagnostic view of one item's lineage.
- :func:`collect_provenance` — flatten all items from a bundle into a
  ``list[ProvenanceEntry]`` for UI timelines and diagnostics.
"""

from __future__ import annotations

import time

from pydantic import BaseModel, ConfigDict, Field

from agent.context.models import ContextBundle, ContextItem, ContextSource


class ProvenanceEntry(BaseModel):
    """Lightweight record of where one ContextItem came from.

    Used by Historian timelines and diagnostic endpoints; not stored in the
    bundle itself (the full ContextItems are).
    """

    model_config = ConfigDict(frozen=True)

    source_type: ContextSource
    source_id: str
    score: float = 1.0
    origin: str = ""
    timestamp: float = Field(default_factory=time.time)
    retrieval_query: str = ""
    memory_id: str = ""
    token_estimate: int = 0
    content_preview: str = ""

    @classmethod
    def from_item(cls, item: ContextItem) -> "ProvenanceEntry":
        return cls(
            source_type=item.source_type,
            source_id=item.source_id,
            score=item.score,
            origin=item.origin,
            timestamp=item.timestamp,
            retrieval_query=item.retrieval_query,
            memory_id=item.memory_id,
            token_estimate=item.token_estimate,
            content_preview=item.content[:120],
        )


def collect_provenance(bundle: ContextBundle) -> list[ProvenanceEntry]:
    """Return a flat list of :class:`ProvenanceEntry` for every item in the bundle.

    Order: conversation → retrieval → memory → provenance (extra items).
    """
    entries: list[ProvenanceEntry] = []
    for item in bundle.conversation:
        entries.append(ProvenanceEntry.from_item(item))
    for item in bundle.retrieval_items:
        entries.append(ProvenanceEntry.from_item(item))
    for item in bundle.memory_items:
        entries.append(ProvenanceEntry.from_item(item))
    for item in bundle.provenance:
        entries.append(ProvenanceEntry.from_item(item))
    return entries

"""Cross-encoder reranking for two-stage RAG."""

from __future__ import annotations

from typing import Any

from config import settings
from retrieval.chunker import CodeChunk


class CrossEncoderReranker:
    """Rerank candidate chunks with a cross encoder when available."""

    def __init__(self, model_name: str | None = None) -> None:
        self.model_name = model_name or settings.reranker_model
        self._model: Any = None

    def _load_model(self):
        if self._model is None:
            from sentence_transformers import CrossEncoder

            self._model = CrossEncoder(self.model_name)
        return self._model

    def rerank(self, query: str, chunks: list[CodeChunk], k: int = 5) -> list[CodeChunk]:
        """Return the top chunks after cross-encoder scoring.

        If the model cannot be loaded, preserve the original FAISS order so the
        retrieval path remains usable offline.
        """

        if not chunks:
            return []
        try:
            pairs = [(query, chunk.text) for chunk in chunks]
            scores = self._load_model().predict(pairs)
            ranked = sorted(zip(scores, chunks, strict=False), key=lambda item: float(item[0]), reverse=True)
            return [chunk for _, chunk in ranked[:k]]
        except Exception:
            return chunks[:k]

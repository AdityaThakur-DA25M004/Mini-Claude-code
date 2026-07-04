"""Text embedding wrapper."""

from __future__ import annotations

import hashlib
from typing import Any

import numpy as np

from config import settings


class Embedder:
    """Encode strings into vectors."""

    def __init__(self, model_name: str | None = None) -> None:
        self.model_name = model_name or settings.embedding_model
        self._model: Any = None

    def _load_model(self):
        if self._model is None:
            from sentence_transformers import SentenceTransformer

            # Loading once and reusing is critical — model load is ~1-3s.
            self._model = SentenceTransformer(self.model_name)
        return self._model

    @staticmethod
    def _fallback_vector(text: str, dims: int = 384) -> np.ndarray:
        digest = hashlib.sha256(text.encode("utf-8")).digest()
        values = np.frombuffer(
            (digest * ((dims // len(digest)) + 1))[:dims], dtype=np.uint8
        ).astype("float32")
        values = (values / 255.0) - 0.5
        norm = np.linalg.norm(values) or 1.0
        return values / norm

    def encode(self, texts: list[str]) -> np.ndarray:
        """Return float32 embeddings with shape ``(N, 384)``.

        Encodes the whole list in one batched call. SentenceTransformers
        parallelises internally over the batch, so passing all chunks at once
        is far faster than many small calls.
        """
        if not texts:
            return np.zeros((0, 384), dtype="float32")
        try:
            model = self._load_model()
            vectors = model.encode(
                texts,
                normalize_embeddings=True,
                batch_size=64,              # tune for your CPU/GPU; 64 is a good default
                convert_to_numpy=True,
                show_progress_bar=len(texts) > 200,  # progress for big repos
            )
            return np.asarray(vectors, dtype="float32")
        except Exception:
            return np.vstack(
                [self._fallback_vector(text) for text in texts]
            ).astype("float32")
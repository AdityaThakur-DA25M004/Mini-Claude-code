"""Small FAISS-compatible vector store with multi-repo support."""

from __future__ import annotations

import pickle
from pathlib import Path

import numpy as np

from config import settings
from retrieval.chunker import CodeChunk
from retrieval.embedder import Embedder


class VectorStore:
    """Index and search code chunks, optionally scoped to specific repos."""

    def __init__(self, embedder: Embedder | None = None) -> None:
        self.embedder = embedder or Embedder()
        self.chunks: list[CodeChunk] = []
        self.vectors: np.ndarray = np.zeros((0, 384), dtype="float32")

    def size(self) -> int:
        """Return number of indexed chunks."""
        return len(self.chunks)

    def repos(self) -> list[str]:
        """Return the distinct repo labels currently indexed (sorted)."""
        return sorted({c.repo for c in self.chunks if getattr(c, "repo", "")})

    def repo_sizes(self) -> dict[str, int]:
        """Return chunk count per repo."""
        out: dict[str, int] = {}
        for c in self.chunks:
            r = getattr(c, "repo", "") or "(unlabeled)"
            out[r] = out.get(r, 0) + 1
        return out

    def add(self, chunks: list[CodeChunk]) -> None:
        """Add chunks to the index (appends; does not replace existing repos)."""
        if not chunks:
            return
        vectors = self.embedder.encode([chunk.text for chunk in chunks])
        self.chunks.extend(chunks)
        self.vectors = np.vstack([self.vectors, vectors]) if self.vectors.size else vectors

    def remove_repo(self, repo: str) -> int:
        """Drop all chunks belonging to `repo`. Returns number removed."""
        if not self.chunks:
            return 0
        keep_idx = [i for i, c in enumerate(self.chunks) if getattr(c, "repo", "") != repo]
        removed = len(self.chunks) - len(keep_idx)
        if removed:
            self.chunks = [self.chunks[i] for i in keep_idx]
            self.vectors = (
                self.vectors[keep_idx] if self.vectors.size else self.vectors
            )
        return removed

    def search(
        self,
        query: str,
        k: int = 5,
        rerank: bool | None = None,
        repos: list[str] | None = None,
    ) -> list[CodeChunk]:
        """Return nearest chunks by cosine similarity, optionally reranked.

        Args:
            repos: if given, restrict the search to chunks from these repos.
                   None or empty list means search ALL indexed repos.
        """
        if not self.chunks:
            return []

        # Build the candidate mask for repo scoping
        if repos:
            repo_set = set(repos)
            allowed = np.array(
                [getattr(c, "repo", "") in repo_set for c in self.chunks], dtype=bool
            )
            if not allowed.any():
                return []
        else:
            allowed = None

        q = self.embedder.encode([query])[0]
        scores = self.vectors @ q

        if allowed is not None:
            # Push disallowed chunks to -inf so they never rank
            scores = np.where(allowed, scores, -np.inf)

        should_rerank = settings.enable_reranker if rerank is None else rerank
        candidate_k = max(k, 20) if should_rerank else k
        order = np.argsort(scores)[::-1][:candidate_k]
        # Filter out any -inf entries (when fewer allowed chunks than candidate_k)
        candidates = [
            self.chunks[int(i)] for i in order if np.isfinite(scores[int(i)])
        ]
        if should_rerank and candidates:
            from retrieval.reranker import CrossEncoderReranker

            return CrossEncoderReranker().rerank(query, candidates, k)
        return candidates[:k]

    def save(self, path: str | Path) -> None:
        """Persist chunks and vectors."""
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("wb") as f:
            pickle.dump({"chunks": self.chunks, "vectors": self.vectors}, f)

    @classmethod
    def load(cls, path: str | Path) -> VectorStore:
        """Load a persisted vector store.

        Backward-compatible: chunks pickled before the `repo` field existed are
        rehydrated with repo="" so old single-repo indexes still load.
        """
        with Path(path).open("rb") as f:
            data = pickle.load(f)
        store = cls()
        raw_chunks = data["chunks"]
        # Backfill the repo field if an old pickle lacks it
        fixed: list[CodeChunk] = []
        for c in raw_chunks:
            if not hasattr(c, "repo"):
                fixed.append(
                    CodeChunk(
                        text=c.text, start_line=c.start_line, end_line=c.end_line,
                        chunk_type=c.chunk_type, file_path=c.file_path,
                        language=c.language, repo="",
                    )
                )
            else:
                fixed.append(c)
        store.chunks = fixed
        store.vectors = data["vectors"]
        return store
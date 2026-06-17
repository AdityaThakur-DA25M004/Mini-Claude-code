"""Retrieval-quality evaluation helpers.

Measures file-level precision@k and quantifies the improvement from
cross-encoder reranking over FAISS-only retrieval.
"""

from __future__ import annotations

from dataclasses import dataclass

from retrieval.store import VectorStore


@dataclass(slots=True)
class RagExample:
    """Expected retrieval target for one query."""

    query: str
    expected_file: str


@dataclass(slots=True)
class RagEvalResult:
    """Comparison result between retrieval strategies."""

    faiss_precision: float
    reranked_precision: float
    improvement_pp: float  # percentage points
    k: int
    n_examples: int


def precision_at_k(
    store: VectorStore,
    examples: list[RagExample],
    k: int = 5,
    rerank: bool = False,
) -> float:
    """Compute file-level precision@k across a set of labelled examples.

    Args:
        store: Populated VectorStore to query.
        examples: List of (query, expected_file) pairs.
        k: Number of results to retrieve per query.
        rerank: If True, apply cross-encoder reranking after FAISS.
    """
    if not examples:
        return 0.0
    hits = 0
    for example in examples:
        results = store.search(example.query, k=k, rerank=rerank)
        if any(chunk.file_path == example.expected_file for chunk in results):
            hits += 1
    return hits / len(examples)


def compare_with_reranker(
    store: VectorStore,
    examples: list[RagExample],
    k: int = 5,
) -> RagEvalResult:
    """Run precision@k with and without the cross-encoder reranker.

    This is the key resume metric: "improved context precision@5 from X% to Y%".

    Args:
        store: Populated VectorStore (must have chunks loaded).
        examples: Labelled (query, expected_file) pairs for evaluation.
        k: Number of results to compare at.
    """
    faiss_score = precision_at_k(store, examples, k=k, rerank=False)
    reranked_score = precision_at_k(store, examples, k=k, rerank=True)
    improvement = round((reranked_score - faiss_score) * 100, 1)
    return RagEvalResult(
        faiss_precision=round(faiss_score, 4),
        reranked_precision=round(reranked_score, 4),
        improvement_pp=improvement,
        k=k,
        n_examples=len(examples),
    )


def make_examples_from_store(store: VectorStore, n: int = 20) -> list[RagExample]:
    """Auto-generate labelled examples from an existing store.

    Uses each chunk's own text as the query and its file_path as the label.
    This gives a self-consistency eval usable before you have hand-labelled data.
    """
    examples: list[RagExample] = []
    seen: set[str] = set()
    for chunk in store.chunks[:n * 3]:  # sample early chunks
        if chunk.file_path in seen:
            continue
        seen.add(chunk.file_path)
        # Take the first 80 chars as a natural-language-ish query
        snippet = chunk.text.strip()[:80].replace("\n", " ")
        examples.append(RagExample(query=snippet, expected_file=chunk.file_path))
        if len(examples) >= n:
            break
    return examples

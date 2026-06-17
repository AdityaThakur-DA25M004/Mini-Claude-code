"""Tests for retrieval components."""

from __future__ import annotations

from retrieval.chunker import chunk_file
from retrieval.embedder import Embedder
from retrieval.store import VectorStore


def test_chunker_splits_python_functions(sample_code_python):
    chunks = chunk_file("sample.py", sample_code_python, "python")
    assert chunks
    assert any(chunk.chunk_type == "function" for chunk in chunks)


def test_embedder_returns_expected_shape():
    vectors = Embedder().encode(["def hello(): pass"])
    assert vectors.shape[0] == 1
    assert vectors.shape[1] == 384


def test_vector_store_roundtrip(tmp_path, sample_chunk):
    store = VectorStore()
    store.add([sample_chunk])
    assert store.size() == 1
    assert store.search("add numbers", k=1)
    path = tmp_path / "store.pkl"
    store.save(path)
    loaded = VectorStore.load(path)
    assert loaded.size() == 1

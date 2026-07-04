"""Retrieval wrapper: RAG context assembly + indexed-repo helpers.

Extracted verbatim from ``ui/app.py``'s ``_retrieve_context`` (only the module
location and explicit ``index_dir``/``store_path`` parameters differ).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from github_integration.repo_loader import (
    add_repo_to_index,
    load_manifest,
    remove_repo_from_index,
    repo_label,
)
from retrieval.repo_summary import (
    format_authors_for_prompt,
    format_for_prompt,
    format_multi_authors,
    format_multi_overview,
    is_author_query,
    is_index_query,
    is_overview_query,
    load_all_summaries,
)
from ui.bootstrap import INDEX_DIR, STORE_PATH

__all__ = [
    "has_index",
    "indexed_repos",
    "retrieve_context",
    "add_repo",
    "remove_repo",
    "manifest",
    "search",
    "label_for",
]


def label_for(url: str) -> str:
    """Human label for a repository URL."""
    return repo_label(url)


def add_repo(url: str, *, index_dir: Path = INDEX_DIR) -> Any:
    """Clone, chunk, and embed a repository into the shared index; returns the store."""
    return add_repo_to_index(url, index_dir=str(index_dir))


def remove_repo(label: str, *, index_dir: Path = INDEX_DIR) -> None:
    """Remove a repository from the shared index."""
    remove_repo_from_index(label, index_dir=str(index_dir))


def manifest(index_dir: Path = INDEX_DIR) -> dict[str, Any]:
    """Return the index manifest (``{"repos": {label: meta}}``)."""
    return load_manifest(index_dir)


def search(query: str, k: int = 5, *, store_path: Path = STORE_PATH) -> list[Any]:
    """Semantic search over the shared vector store; returns chunk objects."""
    if not store_path.exists():
        return []
    from retrieval.store import VectorStore
    store = VectorStore.load(str(store_path))
    return store.search(query, k=k)


def has_index(store_path: Path = STORE_PATH) -> bool:
    """True when a vector store exists on disk."""
    return store_path.exists()


def indexed_repos(index_dir: Path = INDEX_DIR, store_path: Path = STORE_PATH) -> list[str]:
    """Labels of every indexed repo, or ``[]`` when no index exists."""
    if not store_path.exists():
        return []
    return list(load_all_summaries(index_dir).keys())


def retrieve_context(
    prompt: str,
    k: int = 5,
    scope: list[str] | None = None,
    *,
    index_dir: Path = INDEX_DIR,
    store_path: Path = STORE_PATH,
) -> tuple[str, str]:
    """Return (context_text, status): 'summary'|'author'|'chunks'|'miss'|'no_index'|'error'.

    scope: optional list of repo labels to restrict retrieval to. None/empty
    means search across ALL indexed repos.
    """
    if not store_path.exists():
        return "", "no_index"

    summaries = load_all_summaries(index_dir)

    # Meta-question about the index itself ("which repos are indexed?") →
    # ALWAYS list every indexed repo, ignoring scope.
    if is_index_query(prompt):
        if summaries:
            return format_multi_overview(summaries), "summary"
        return "No repositories are indexed.", "summary"

    scoped_summaries = (
        {k_: v for k_, v in summaries.items() if k_ in scope} if scope else summaries
    )

    if is_author_query(prompt):
        if len(scoped_summaries) == 1:
            only = next(iter(scoped_summaries.values()))
            return format_authors_for_prompt(only), "author"
        if scoped_summaries:
            return format_multi_authors(scoped_summaries), "author"

    if is_overview_query(prompt):
        if len(scoped_summaries) == 1:
            only = next(iter(scoped_summaries.values()))
            return format_for_prompt(only), "summary"
        if scoped_summaries:
            return format_multi_overview(scoped_summaries), "summary"

    # Code questions → semantic search over the shared store, repo-scoped.
    try:
        from retrieval.store import VectorStore
        store = VectorStore.load(str(store_path))
        chunks = store.search(prompt, k=k, repos=scope or None)
    except Exception as exc:  # noqa: BLE001 — surfaced to the UI as a status string
        return "", f"error: {exc}"
    if not chunks:
        return "", "miss"
    parts = [
        f"# [{getattr(c, 'repo', '?')}] {c.file_path} lines {c.start_line}-{c.end_line}\n{c.text}"
        for c in chunks
    ]
    return "\n\n".join(parts), "chunks"

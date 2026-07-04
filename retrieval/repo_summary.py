"""Repo-level summary: a small JSON written alongside store.pkl at index time,
read by the chat tab for overview questions where chunk retrieval is the wrong tool."""

from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

from retrieval.repo_author import detect_authors, format_authors

# Patterns that mean "tell me about the repo as a whole", not "find this symbol".
_OVERVIEW_PATTERNS = [
    # "what does/is the repository contain/about/do", "what's this repo about"
    r"\bwhat\b.{0,20}\b(?:repo|repository|project|codebase)\b.{0,20}\b(?:contain|contains|about|do|does|for|is)\b",
    r"\bwhat(?:'s| is)\b.{0,20}\b(?:repo|repository|project|codebase)\b",
    r"\bwhat (?:repo|repository|projects?|is in)\b",
    r"\b(?:tell me|describe|explain|summar(?:y|ise|ize)|overview)\b.{0,25}\b(?:repo|repository|project|codebase)\b",
    r"\bwhich (?:repo|repository|projects?)\b",
    r"\b(?:list|show|describe) (?:the )?(?:repo|repository|projects?|structure|files?|folders?)\b",
    r"\b(?:overview|summary|readme|structure|layout|architecture)\b",
    r"\bavailable in (?:my )?context\b",
]
_OVERVIEW_RE = re.compile("|".join(_OVERVIEW_PATTERNS), re.IGNORECASE)

# Meta-questions about the INDEX ITSELF ("what repos are indexed", "which
# repositories do you have"). These always route to the multi-repo overview
# listing EVERY indexed repo — never to chunk search, which only sees a subset.
#
# IMPORTANT: must be SPECIFIC. "what does the repository contain" is NOT an index
# question — it's an overview of the (scoped) repo. We treat it as an index
# question only when it explicitly references index state (indexed/loaded/
# available) or uses a listing verb with PLURAL repos.
_INDEX_PATTERNS = [
    r"\brep(?:o|os|ository|ositories)\b.{0,30}\b(?:indexed|loaded|available|in memory|do you have|are there|are loaded|are available)\b",
    r"\b(?:indexed|loaded|available)\b.{0,20}\brep(?:o|os|ository|ositories)\b",
    r"\b(?:list|show|how many|which)\b.{0,30}\brep(?:os|ositories)\b",
    r"\bhow many\b.{0,20}\brep(?:o|os|ository|ositories)\b",
    r"\bwhat\b.{0,15}\brep(?:os|ositories)\b\s+(?:are|do|exist|available|indexed)",
]
_INDEX_RE = re.compile("|".join(_INDEX_PATTERNS), re.IGNORECASE)

# Patterns specifically asking WHO created the repo. These route to a compact
# authorship block (metadata) instead of dumping the whole README.
_AUTHOR_PATTERNS = [
    r"\bwho (?:made|wrote|created|authored|built|owns?|develop(?:ed|s)?)\b",
    r"\b(?:author|authors|creator|creators|maintainer|maintainers|owner|owners)\b",
    r"\bwhose (?:repo|repository|project|code)\b",
    r"\bcredited?\b",
]
_AUTHOR_RE = re.compile("|".join(_AUTHOR_PATTERNS), re.IGNORECASE)

# Limit how much of README we keep — enough to answer, not enough to blow context.
README_CHAR_LIMIT = 4000
TREE_ENTRY_LIMIT = 200


def summary_path_for(store_path: str | Path) -> Path:
    """Companion path: foo/store.pkl -> foo/summary.json."""
    p = Path(store_path)
    return p.with_name("summary.json")


def is_overview_query(prompt: str) -> bool:
    """Heuristic: does this question want a repo overview rather than a code lookup?"""
    return bool(_OVERVIEW_RE.search(prompt))


def is_index_query(prompt: str) -> bool:
    """Heuristic: is the user asking which repositories are in the index?

    These meta-questions must list ALL indexed repos from the manifest/summaries,
    never from chunk search (which only surfaces a subset).
    """
    return bool(_INDEX_RE.search(prompt))


def is_author_query(prompt: str) -> bool:
    """Heuristic: is the user asking WHO made the repository?"""
    return bool(_AUTHOR_RE.search(prompt))


def build_summary(repo_url: str, repo_root: Path, indexed_chunks: int) -> dict[str, Any]:
    """Build a compact summary dict for the indexed repo."""
    repo_root = Path(repo_root)

    # README — try common names, take the first that exists
    readme_text = ""
    readme_name = ""
    for candidate in ("README.md", "README.rst", "README.txt", "README",
                      "readme.md", "ReadMe.md"):
        p = repo_root / candidate
        if p.is_file():
            try:
                readme_text = p.read_text(encoding="utf-8", errors="replace")[:README_CHAR_LIMIT]
                readme_name = candidate
                break
            except OSError:
                continue

    # Top-level entries (directories first, then files), capped
    top_level: list[str] = []
    try:
        entries = sorted(
            (p for p in repo_root.iterdir() if not p.name.startswith(".")),
            key=lambda p: (not p.is_dir(), p.name.lower()),
        )
        for p in entries[:TREE_ENTRY_LIMIT]:
            top_level.append(f"{p.name}/" if p.is_dir() else p.name)
    except OSError:
        pass

    # Language histogram by extension
    ext_counts: Counter[str] = Counter()
    for p in repo_root.rglob("*"):
        if p.is_file() and ".git" not in p.parts and p.suffix:
            ext_counts[p.suffix.lower()] += 1
    top_extensions = dict(ext_counts.most_common(10))

    # Authorship from authoritative metadata sources (NOT README prose)
    authors = detect_authors(repo_url, repo_root)

    # Friendly repo name from the URL rather than the local folder ("source")
    repo_name = repo_root.name
    m = re.search(r"github\.com[/:][\w.-]+/([\w.-]+?)(?:\.git)?/?$", repo_url or "")
    if m:
        repo_name = m.group(1)

    return {
        "repo_url": repo_url,
        "repo_name": repo_name,
        "indexed_chunks": indexed_chunks,
        "top_level": top_level,
        "top_extensions": top_extensions,
        "readme_name": readme_name,
        "readme_excerpt": readme_text,
        "authors": authors,
    }


def write_summary(store_path: str | Path, summary: dict[str, Any]) -> Path:
    """Persist the summary next to the vector store."""
    out = summary_path_for(store_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return out


def load_summary(store_path: str | Path) -> dict[str, Any] | None:
    """Read summary if present; None if missing or unreadable."""
    p = summary_path_for(store_path)
    if not p.exists():
        return None
    try:
        data: dict[str, Any] = json.loads(p.read_text(encoding="utf-8"))
        return data
    except (OSError, json.JSONDecodeError):
        return None


def format_authors_for_prompt(summary: dict[str, Any]) -> str:
    """Render ONLY the authorship block — used for 'who made this' questions.

    This avoids dumping the entire README when the user only asked who made it.
    """
    record = summary.get("authors") or {}
    header = f"# Repository: {summary.get('repo_name', '?')}\n" \
             f"Source: {summary.get('repo_url', '?')}\n\n"
    return header + format_authors(record)


def format_for_prompt(summary: dict[str, Any]) -> str:
    """Render the full summary as a context block to inject into the prompt."""
    lines = [
        f"# Repository: {summary.get('repo_name', '?')}",
        f"Source: {summary.get('repo_url', '?')}",
        f"Indexed chunks: {summary.get('indexed_chunks', 0)}",
        "",
    ]

    # Authorship right at the top so overview answers can name the author
    record = summary.get("authors") or {}
    auth_block = format_authors(record)
    if auth_block and "could not be determined" not in auth_block:
        lines.append(auth_block)
        lines.append("")

    exts = summary.get("top_extensions") or {}
    if exts:
        ext_str = ", ".join(f"{k} ({v})" for k, v in exts.items())
        lines.append(f"File types: {ext_str}")
        lines.append("")

    top_level = summary.get("top_level") or []
    if top_level:
        lines.append("Top-level entries:")
        lines.extend(f"  - {entry}" for entry in top_level)
        lines.append("")

    readme = summary.get("readme_excerpt") or ""
    if readme:
        lines.append(f"## {summary.get('readme_name', 'README')} (excerpt)")
        lines.append(readme)
    return "\n".join(lines)


# ── Multi-repo helpers (Option B) ─────────────────────────────────────────────
def load_all_summaries(index_dir: str | Path = "repo_index") -> dict[str, dict]:
    """Load every per-repo summary from repo_index/summaries/.

    Returns {repo_label: summary_dict}.
    """
    summaries_dir = Path(index_dir) / "summaries"
    out: dict[str, dict] = {}
    if not summaries_dir.exists():
        return out
    for p in summaries_dir.glob("*.json"):
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            label = data.get("repo_name") or p.stem.replace("__", "/")
            # Prefer the slug-derived label for consistency with chunk tags
            label = p.stem.replace("__", "/")
            out[label] = data
        except (OSError, json.JSONDecodeError):
            continue
    return out


def format_multi_overview(summaries: dict[str, dict]) -> str:
    """Render a combined overview of all indexed repos."""
    if not summaries:
        return "No repositories are indexed."
    lines = [f"# Indexed repositories ({len(summaries)})", ""]
    for label, summ in sorted(summaries.items()):
        chunks = summ.get("indexed_chunks", 0)
        exts = summ.get("top_extensions") or {}
        main_lang = max(exts, key=lambda ext: exts[ext]) if exts else "?"
        lines.append(f"## {label}")
        lines.append(f"- Source: {summ.get('repo_url', '?')}")
        lines.append(f"- Chunks: {chunks} · Main file type: {main_lang}")
        record = summ.get("authors") or {}
        owner = record.get("github_owner", "")
        if owner:
            lines.append(f"- {owner}")
        lines.append("")
    return "\n".join(lines)


def format_multi_authors(summaries: dict[str, dict]) -> str:
    """Render authorship for all indexed repos."""
    if not summaries:
        return "No repositories are indexed."
    lines = ["# Authorship of indexed repositories", ""]
    for label, summ in sorted(summaries.items()):
        lines.append(f"## {label}")
        lines.append(format_authors(summ.get("authors") or {}))
        lines.append("")
    return "\n".join(lines)
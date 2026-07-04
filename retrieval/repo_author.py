"""Detect repository authorship from authoritative sources.

Order of preference (most to least reliable):
  1. GitHub owner parsed from the clone URL — always present, unambiguous.
  2. Git commit authors from the local clone — the real people who wrote it.
  3. Declared author fields in manifest files (pyproject.toml, package.json,
     *.opam, *.tex \\author{}) — self-reported but often accurate.

We deliberately do NOT scrape the README prose for names — that's unreliable
and is exactly what produced bad answers before. Authorship should come from
metadata, not free text.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path
from typing import Any


def _github_owner(repo_url: str) -> str:
    """Parse the owner/repo from a GitHub URL."""
    m = re.search(r"github\.com[/:]([\w.-]+)/([\w.-]+?)(?:\.git)?/?$", repo_url or "")
    if not m:
        return ""
    owner, repo = m.group(1), m.group(2)
    return f"{owner} (GitHub owner of {owner}/{repo})"


def _git_authors(repo_root: Path, max_commits: int = 200) -> list[str]:
    """Return distinct commit authors, most frequent first.

    Works even on a shallow (depth=1) clone — it just sees fewer commits.
    """
    try:
        from git import Repo
    except Exception:
        return []
    try:
        repo = Repo(repo_root)
    except Exception:
        return []
    counts: Counter[str] = Counter()
    try:
        for commit in repo.iter_commits(max_count=max_commits):
            name = (commit.author.name or "").strip()
            email = (commit.author.email or "").strip()
            if name:
                label = f"{name} <{email}>" if email else name
                counts[label] += 1
    except Exception:
        return []
    return [name for name, _ in counts.most_common()]


def _manifest_authors(repo_root: Path) -> list[str]:
    """Pull declared authors from common manifest / source files."""
    found: list[str] = []

    # pyproject.toml -> [project] authors / [tool.poetry] authors
    pyproject = repo_root / "pyproject.toml"
    if pyproject.is_file():
        try:
            text = pyproject.read_text(encoding="utf-8", errors="replace")
            for m in re.finditer(r'name\s*=\s*"([^"]+)"', text):
                # crude but catches authors = [{name = "..."}]
                found.append(m.group(1))
        except OSError:
            pass

    # package.json -> "author"
    pkg = repo_root / "package.json"
    if pkg.is_file():
        try:
            data = json.loads(pkg.read_text(encoding="utf-8", errors="replace"))
            author = data.get("author")
            if isinstance(author, str) and author:
                found.append(author)
            elif isinstance(author, dict) and author.get("name"):
                found.append(author["name"])
        except (OSError, json.JSONDecodeError):
            pass

    # *.opam -> maintainer / authors
    for opam in repo_root.glob("*.opam"):
        try:
            text = opam.read_text(encoding="utf-8", errors="replace")
            for m in re.finditer(r'authors?:\s*\[?\s*"([^"]+)"', text):
                found.append(m.group(1))
        except OSError:
            pass

    # *.tex -> \author{...}
    for tex in list(repo_root.glob("*.tex")) + list(repo_root.glob("**/*.tex"))[:5]:
        try:
            text = tex.read_text(encoding="utf-8", errors="replace")
            for m in re.finditer(r"\\author\{([^}]+)\}", text):
                # strip latex commands like \\, \and
                cleaned = re.sub(r"\\[a-zA-Z]+", " ", m.group(1))
                cleaned = re.sub(r"\s+", " ", cleaned).strip(" ,")
                if cleaned:
                    found.append(cleaned)
        except OSError:
            pass

    # De-dupe preserving order
    seen: set[str] = set()
    uniq = []
    for a in found:
        if a not in seen:
            seen.add(a)
            uniq.append(a)
    return uniq


def detect_authors(repo_url: str, repo_root: Path) -> dict[str, Any]:
    """Return a structured authorship record from authoritative sources."""
    repo_root = Path(repo_root)
    return {
        "github_owner": _github_owner(repo_url),
        "git_authors": _git_authors(repo_root),
        "manifest_authors": _manifest_authors(repo_root),
    }


def format_authors(record: dict[str, Any]) -> str:
    """Render the authorship record as a short context block for the LLM."""
    lines: list[str] = []
    owner = record.get("github_owner")
    git_authors = record.get("git_authors") or []
    manifest = record.get("manifest_authors") or []

    if owner:
        lines.append(f"GitHub owner: {owner}")
    if git_authors:
        shown = ", ".join(git_authors[:5])
        lines.append(f"Git commit authors: {shown}")
    if manifest:
        lines.append(f"Declared authors (manifest/source): {', '.join(manifest[:5])}")

    if not lines:
        return "Authorship: could not be determined from repository metadata."
    return "Authorship (from repository metadata):\n" + "\n".join(f"  - {ln}" for ln in lines)
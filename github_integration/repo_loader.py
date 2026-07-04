"""Clone and index GitHub repositories into a shared multi-repo vector store."""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

from retrieval.chunker import chunk_file
from retrieval.repo_summary import build_summary
from retrieval.store import VectorStore
from utils.logger import get_logger
from utils.retry import retry_api

logger = get_logger(__name__)


class RepoLoadError(RuntimeError):
    """Raised when a repository cannot be loaded."""


MAX_FILE_BYTES = 1_000_000

LANG_BY_EXT = {
    ".py": "python", ".js": "javascript", ".jsx": "javascript",
    ".ts": "typescript", ".tsx": "typescript", ".go": "go", ".java": "java",
    ".rs": "rust", ".ml": "ocaml", ".mli": "ocaml", ".c": "c", ".h": "c",
    ".cpp": "cpp", ".hpp": "cpp", ".cs": "csharp", ".rb": "ruby",
    ".kt": "kotlin", ".swift": "swift", ".sh": "bash", ".md": "markdown",
    ".tex": "latex",
}

SKIP_DIRS = {
    ".git", "node_modules", "venv", ".venv", "env", "__pycache__",
    "dist", "build", "target", ".next", ".nuxt", "vendor", "_build",
    ".pytest_cache", ".mypy_cache", ".tox", "site-packages", ".idea",
    ".vscode", "coverage", ".cache", "_opam",
}


def _validate_github_url(repo_url: str) -> None:
    repo_url = (repo_url or "").strip()
    if not re.match(r"^https://github\.com/[\w.-]+/[\w.-]+/?$", repo_url):
        raise RepoLoadError(f"Only GitHub HTTPS repository URLs are supported: {repo_url}")


def repo_slug(repo_url: str) -> str:
    """Stable identifier for a repo, e.g. 'owner/name' -> 'owner__name'."""
    repo_url = (repo_url or "").strip()
    m = re.search(r"github\.com[/:]([\w.-]+)/([\w.-]+?)(?:\.git)?/?\s*$", repo_url)
    if not m:
        raise RepoLoadError(f"Cannot derive slug from URL: {repo_url}")
    return f"{m.group(1)}__{m.group(2)}"


def repo_label(repo_url: str) -> str:
    """Human-friendly label, e.g. 'owner/name'."""
    return repo_slug(repo_url).replace("__", "/")


# ── Manifest: tracks which repos live in the shared index ─────────────────────
def manifest_path(index_dir: str | Path) -> Path:
    return Path(index_dir) / "manifest.json"


def load_manifest(index_dir: str | Path) -> dict:
    p = manifest_path(index_dir)
    if not p.exists():
        return {"repos": {}}
    try:
        data: dict = json.loads(p.read_text(encoding="utf-8"))
        return data
    except (OSError, json.JSONDecodeError):
        return {"repos": {}}


def save_manifest(index_dir: str | Path, manifest: dict) -> None:
    p = manifest_path(index_dir)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(manifest, indent=2), encoding="utf-8")


@retry_api()
def clone_repo(repo_url: str, local_path: str | Path) -> Path:
    """Shallow-clone a GitHub repo if not already present."""
    _validate_github_url(repo_url)
    target = Path(local_path)

    if target.exists() and (target / ".git").exists():
        logger.info("repo_reuse", path=str(target))
        return target
    if target.exists():
        logger.warning("repo_stub_removed", path=str(target))
        shutil.rmtree(target, ignore_errors=True)

    try:
        from git import Repo
        logger.info("repo_clone", url=repo_url, path=str(target))
        Repo.clone_from(
            repo_url, target, depth=1, single_branch=True,
            multi_options=["--filter=blob:none"],
        )
        return target
    except Exception as exc:
        try:
            from git import Repo
            if target.exists():
                shutil.rmtree(target, ignore_errors=True)
            logger.info("repo_clone_fallback", url=repo_url)
            Repo.clone_from(repo_url, target, depth=1, single_branch=True)
            return target
        except Exception as exc2:
            raise RepoLoadError(str(exc2)) from exc


# Extensionless filenames worth indexing (build scripts, dockerfiles, etc.)
KNOWN_FILENAMES = {
    "makefile", "dockerfile", "rakefile", "gemfile", "procfile",
    "build", "check", "clean", "coverage", "docs", "install",
    "lint", "publish", "test", "setup", "configure",
}


def _wanted_file(p: Path, extensions: set[str]) -> bool:
    """Decide whether a file should be indexed.

    Matches by extension, by known extensionless name, by being inside a
    scripts/ or bin/ directory, or by having a shebang (#!) first line.
    """
    if p.suffix in extensions:
        return True
    name = p.name.lower()
    if name in KNOWN_FILENAMES:
        return True
    # Anything directly inside a scripts/ or bin/ directory
    parts = {part.lower() for part in p.parts}
    if "scripts" in parts or "bin" in parts:
        # still skip obvious binaries
        if p.suffix in {".exe", ".dll", ".so", ".dylib", ".bin", ".o"}:
            return False
        return True
    # Shebang scripts (e.g. #!/usr/bin/env bash) with no extension
    if not p.suffix:
        try:
            with p.open("rb") as fh:
                head = fh.read(2)
            if head == b"#!":
                return True
        except OSError:
            return False
    return False


def _iter_source_files(repo_path: Path, extensions: set[str]):
    import os
    repo_root = repo_path.resolve()
    for dirpath, dirnames, filenames in os.walk(repo_path):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for fname in filenames:
            p = Path(dirpath) / fname
            if p.is_symlink() or not _wanted_file(p, extensions):
                continue
            try:
                p.resolve().relative_to(repo_root)
            except ValueError:
                continue
            try:
                if p.stat().st_size > MAX_FILE_BYTES:
                    continue
            except OSError:
                continue
            yield p


def _language_for(path: Path) -> str:
    """Best-effort language label for a file (handles extensionless scripts)."""
    if path.suffix in LANG_BY_EXT:
        return LANG_BY_EXT[path.suffix]
    name = path.name.lower()
    if name in ("makefile",):
        return "makefile"
    if name == "dockerfile":
        return "dockerfile"
    # extensionless script — peek at shebang
    try:
        first = path.read_text(encoding="utf-8", errors="ignore").splitlines()[:1]
        if first and first[0].startswith("#!"):
            line = first[0].lower()
            if "python" in line:
                return "python"
            if any(s in line for s in ("bash", "sh", "zsh")):
                return "bash"
    except (OSError, IndexError):
        pass
    return "bash" if not path.suffix else "text"


def _chunk_repo(repo_url: str, repo_path: Path, extensions: set[str]) -> tuple[list, int]:
    """Read + chunk all files in one repo, tagging chunks with the repo label."""
    label = repo_label(repo_url)
    all_chunks = []
    files_seen = 0
    for path in _iter_source_files(repo_path, extensions):
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        language = _language_for(path)
        rel = str(path.relative_to(repo_path))
        all_chunks.extend(chunk_file(rel, text, language, repo=label))
        files_seen += 1
    return all_chunks, files_seen


def add_repo_to_index(
    repo_url: str,
    index_dir: str = "repo_index",
    file_exts: list[str] | None = None,
) -> VectorStore:
    """Clone a repo and ADD it to the shared multi-repo index (non-destructive).

    Existing repos in the index are preserved. Re-adding the same repo replaces
    that repo's chunks only. Each repo's source lives at
    repo_index/sources/<slug>/ and its summary at repo_index/summaries/<slug>.json.
    """
    extensions = set(file_exts or LANG_BY_EXT.keys())
    repo_url = (repo_url or "").strip()
    index_dir_p = Path(index_dir)
    slug = repo_slug(repo_url)
    label = repo_label(repo_url)

    source_dir = index_dir_p / "sources" / slug
    store_path = index_dir_p / "store.pkl"
    summaries_dir = index_dir_p / "summaries"

    # 1. Clone
    repo_path = clone_repo(repo_url, source_dir)

    # 2. Chunk (tagged with repo label)
    chunks, files_seen = _chunk_repo(repo_url, repo_path, extensions)
    logger.info("repo_chunked", repo=label, files=files_seen, chunks=len(chunks))

    # 3. Load existing shared store (or new), drop any old copy of this repo, add
    if store_path.exists():
        store = VectorStore.load(str(store_path))
        removed = store.remove_repo(label)
        if removed:
            logger.info("repo_reindex_removed_old", repo=label, removed=removed)
    else:
        store = VectorStore()
    store.add(chunks)
    store.save(str(store_path))

    # 4. Per-repo summary (with authorship)
    try:
        summary = build_summary(repo_url, repo_path, len(chunks))
        summaries_dir.mkdir(parents=True, exist_ok=True)
        (summaries_dir / f"{slug}.json").write_text(
            json.dumps(summary, indent=2), encoding="utf-8"
        )
    except Exception as exc:
        logger.warning("repo_summary_failed", repo=label, error=str(exc))
        summary = {}

    # 5. Update manifest
    manifest = load_manifest(index_dir_p)
    manifest["repos"][label] = {
        "url": repo_url,
        "slug": slug,
        "chunks": len(chunks),
        "files": files_seen,
        "authors": summary.get("authors", {}),
    }
    save_manifest(index_dir_p, manifest)

    logger.info("repo_indexed", repo=label, chunks=store.size(), total_repos=len(manifest["repos"]))
    return store


def remove_repo_from_index(repo_url_or_label: str, index_dir: str = "repo_index") -> bool:
    """Remove one repo's chunks, source, and summary from the shared index."""
    index_dir_p = Path(index_dir)
    label = repo_url_or_label
    if "github.com" in repo_url_or_label:
        label = repo_label(repo_url_or_label)
    slug = label.replace("/", "__")

    store_path = index_dir_p / "store.pkl"
    if store_path.exists():
        store = VectorStore.load(str(store_path))
        store.remove_repo(label)
        store.save(str(store_path))

    shutil.rmtree(index_dir_p / "sources" / slug, ignore_errors=True)
    (index_dir_p / "summaries" / f"{slug}.json").unlink(missing_ok=True)

    manifest = load_manifest(index_dir_p)
    manifest["repos"].pop(label, None)
    save_manifest(index_dir_p, manifest)
    logger.info("repo_removed", repo=label)
    return True


# ── Backwards-compatible single-repo entry point ──────────────────────────────
def load_repo(repo_url: str, local_path: str, save_path: str,
              file_exts: list[str] | None = None) -> VectorStore:
    """Legacy single-repo API — now delegates to the multi-repo index.

    `local_path` and `save_path` are interpreted to derive the index dir
    (the parent of save_path), so existing callers keep working.
    """
    index_dir = str(Path(save_path).parent)
    return add_repo_to_index(repo_url, index_dir=index_dir, file_exts=file_exts)
"""RepositoryMapBuilder: hierarchical summary of a repository for PlannerStack."""

from __future__ import annotations

from pathlib import PurePosixPath, PureWindowsPath
from typing import Any

from agent.repository.models import MapSection, RepositoryMap, RepositorySnapshot


# Directory names that are always excluded from map sections
_EXCLUDE_PREFIXES = frozenset({
    ".venv", "__pycache__", ".git", ".github", ".cache",
    "node_modules", "repo_index", ".pytest_cache",
})

# Human-readable descriptions for well-known sections
_SECTION_LABELS: dict[str, str] = {
    "agent":             "Core agent: graph, planner, tools, nodes",
    "tests":             "Test suite",
    "ui":                "Streamlit UI",
    "utils":             "Shared utilities",
    "retrieval":         "Semantic retrieval (FAISS/embeddings)",
    "review":            "Code review subsystem",
    "evals":             "Evaluation harness",
    "github_integration": "GitHub PR integration",
    "sandbox":           "Sandboxed code execution",
    "scripts":           "Developer scripts",
    "workspace":         "Workspace / patch management",
    "prompts":           "Prompt templates",
    "docs":              "Design documents",
    "root":              "Root-level entry points and configuration",
}


class RepositoryMapBuilder:
    """Builds a :class:`RepositoryMap` from a :class:`RepositorySnapshot`."""

    def build(
        self,
        snapshot: RepositorySnapshot,
        *,
        correlation_id: str = "",
    ) -> RepositoryMap:
        """Group snapshot files by top-level directory into sections."""
        groups: dict[str, list[str]] = {}

        for rf in snapshot.files:
            if rf.parse_error and not rf.file_path:
                continue
            section = self._section_for(rf.file_path, snapshot.root_path)
            if section is None:
                continue
            groups.setdefault(section, []).append(rf.file_path)

        # Count symbols per section
        file_to_sym_count: dict[str, int] = {
            rf.file_path: len(rf.symbols) for rf in snapshot.files
        }

        sections: list[MapSection] = []
        for title in sorted(groups):
            files = sorted(groups[title])
            sym_count = sum(file_to_sym_count.get(f, 0) for f in files)
            label = _SECTION_LABELS.get(title, f"{title} subsystem")
            sections.append(
                MapSection(
                    title=title,
                    description=f"{label} · {len(files)} file(s) · ~{sym_count} symbol(s)",
                    files=tuple(files),
                )
            )

        total_syms = sum(len(rf.symbols) for rf in snapshot.files)
        return RepositoryMap(
            correlation_id=correlation_id or snapshot.correlation_id,
            root_path=snapshot.root_path,
            sections=tuple(sections),
            total_files=len(snapshot.files),
            total_symbols=total_syms,
        )

    def _section_for(self, file_path: str, root_path: str) -> str | None:
        """Return the top-level directory name, or ``None`` to skip the file."""
        # Normalise to forward-slash path for cross-platform consistency
        try:
            rel = _relative(file_path, root_path)
        except ValueError:
            return None

        parts = [p for p in rel.split("/") if p]
        if not parts:
            return None

        top = parts[0]
        if top in _EXCLUDE_PREFIXES or top.startswith("."):
            return None

        # Files directly in root_path land in "root" section
        return top if len(parts) > 1 else "root"


def _relative(file_path: str, root_path: str) -> str:
    """Return a forward-slash relative path, compatible with Windows and POSIX."""
    import os
    try:
        rel = os.path.relpath(file_path, root_path)
    except ValueError:
        # Different drive on Windows — skip
        raise ValueError(f"Cannot compute relpath: {file_path!r} vs {root_path!r}")
    return rel.replace("\\", "/")

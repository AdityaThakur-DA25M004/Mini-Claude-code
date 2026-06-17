"""Safe file editing and patch workflow for the coding agent.

Provides the core of two features:
  - Patch Workflow: agent proposes a diff → user approves → apply → run tests.
  - File Editing Mode: read/write project files safely with preview-before-write.

All paths are confined to a configured workspace root; attempts to escape it
(via .., absolute paths, or symlinks) are rejected. Every write is preceded by
a unified-diff preview and can be rolled back.
"""

from __future__ import annotations

import difflib
import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from utils.logger import get_logger

logger = get_logger(__name__)

# File extensions the agent is allowed to edit (defense against writing into
# binaries, secrets, lockfiles, etc.).
EDITABLE_SUFFIXES = {
    ".py", ".js", ".ts", ".tsx", ".jsx", ".go", ".rs", ".java",
    ".md", ".txt", ".json", ".yaml", ".yml", ".toml", ".cfg", ".ini",
    ".html", ".css", ".sh",
}

# Never edit these, even if the suffix matches.
PROTECTED_NAMES = {".env", "id_rsa", "credentials", ".git"}


class PatchError(RuntimeError):
    """Raised when a patch cannot be safely applied."""


@dataclass(slots=True)
class FileChange:
    """A proposed change to a single file."""

    path: str               # path relative to workspace root
    old_content: str
    new_content: str
    is_new_file: bool = False
    is_delete: bool = False

    def diff(self) -> str:
        """Return a unified diff preview of this change."""
        old_lines = self.old_content.splitlines(keepends=True)
        new_lines = self.new_content.splitlines(keepends=True)
        label = self.path
        return "".join(
            difflib.unified_diff(
                old_lines, new_lines,
                fromfile=f"a/{label}", tofile=f"b/{label}",
                lineterm="",
            )
        )

    def stat(self) -> tuple[int, int]:
        """Return (lines_added, lines_removed)."""
        added = removed = 0
        for line in self.diff().splitlines():
            if line.startswith("+") and not line.startswith("+++"):
                added += 1
            elif line.startswith("-") and not line.startswith("---"):
                removed += 1
        return added, removed


@dataclass(slots=True)
class PatchProposal:
    """A set of file changes proposed by the agent, pending approval."""

    changes: list[FileChange] = field(default_factory=list)
    summary: str = ""

    def preview(self) -> str:
        """Return a combined diff preview for all changes."""
        blocks = []
        for change in self.changes:
            action = "create" if change.is_new_file else "delete" if change.is_delete else "modify"
            added, removed = change.stat()
            blocks.append(f"# {action}: {change.path}  (+{added} -{removed})\n{change.diff()}")
        return "\n\n".join(blocks)

    def total_stat(self) -> tuple[int, int, int]:
        """Return (files_changed, total_added, total_removed)."""
        added = removed = 0
        for c in self.changes:
            a, r = c.stat()
            added += a
            removed += r
        return len(self.changes), added, removed


class Workspace:
    """A sandboxed view of a project directory the agent may read and edit."""

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self._backups: dict[str, str | None] = {}  # path -> original content (None = didn't exist)

    # ── path safety ──────────────────────────────────────────────────────────

    def _resolve(self, rel_path: str) -> Path:
        """Resolve a relative path, rejecting anything that escapes the root."""
        # Also check for POSIX-style absolute paths (e.g. /etc/passwd) which
        # Path.is_absolute() misses on Windows because they lack a drive letter.
        if Path(rel_path).is_absolute() or rel_path.startswith("/"):
            raise PatchError(f"Absolute paths are not allowed: {rel_path}")
        target = (self.root / rel_path).resolve()
        try:
            target.relative_to(self.root)
        except ValueError:
            raise PatchError(f"Path escapes workspace root: {rel_path}") from None
        name = Path(rel_path).name
        if name in PROTECTED_NAMES or any(part in PROTECTED_NAMES for part in Path(rel_path).parts):
            raise PatchError(f"Refusing to touch protected path: {rel_path}")
        return target

    def _check_editable(self, rel_path: str) -> None:
        suffix = Path(rel_path).suffix
        if suffix and suffix not in EDITABLE_SUFFIXES:
            raise PatchError(f"File type '{suffix}' is not editable: {rel_path}")

    # ── reading ──────────────────────────────────────────────────────────────

    def read(self, rel_path: str) -> str:
        """Read a file's contents (empty string if it does not exist)."""
        target = self._resolve(rel_path)
        if target.is_symlink():
            raise PatchError(f"Refusing to read symlink: {rel_path}")
        if not target.exists():
            return ""
        return target.read_text(encoding="utf-8")

    def file_tree(self, max_entries: int = 500) -> list[str]:
        """Return a sorted list of editable files relative to the root."""
        out: list[str] = []
        for path in sorted(self.root.rglob("*")):
            if path.is_symlink() or not path.is_file():
                continue
            if ".git" in path.parts or "__pycache__" in path.parts:
                continue
            if path.suffix and path.suffix not in EDITABLE_SUFFIXES:
                continue
            out.append(str(path.relative_to(self.root)))
            if len(out) >= max_entries:
                break
        return out

    # ── proposing changes (no write yet) ─────────────────────────────────────

    def propose_write(self, rel_path: str, new_content: str) -> FileChange:
        """Build a FileChange for writing a file (does not apply it)."""
        self._check_editable(rel_path)
        old = self.read(rel_path)
        target = self._resolve(rel_path)
        return FileChange(
            path=rel_path,
            old_content=old,
            new_content=new_content,
            is_new_file=not target.exists(),
        )

    def propose_patch(self, edits: dict[str, str], summary: str = "") -> PatchProposal:
        """Build a PatchProposal from a mapping of {rel_path: new_content}."""
        changes = [self.propose_write(path, content) for path, content in edits.items()]
        return PatchProposal(changes=changes, summary=summary)

    # ── applying (after approval) ─────────────────────────────────────────────

    def apply(self, proposal: PatchProposal) -> list[str]:
        """Apply every change in a proposal. Returns the list of written paths.

        Records backups so the patch can be rolled back if tests fail.
        """
        written: list[str] = []
        for change in proposal.changes:
            target = self._resolve(change.path)
            # Backup current state for rollback
            self._backups[change.path] = self.read(change.path) if target.exists() else None

            if change.is_delete:
                if target.exists():
                    target.unlink()
                logger.info("patch_delete", path=change.path)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(change.new_content, encoding="utf-8")
                logger.info("patch_write", path=change.path, new=change.is_new_file)
            written.append(change.path)
        return written

    def rollback(self) -> list[str]:
        """Restore all files to their pre-apply state. Returns reverted paths."""
        reverted: list[str] = []
        for rel_path, original in self._backups.items():
            target = self._resolve(rel_path)
            if original is None:
                # File didn't exist before — remove it
                if target.exists():
                    target.unlink()
            else:
                target.write_text(original, encoding="utf-8")
            reverted.append(rel_path)
            logger.info("patch_rollback", path=rel_path)
        self._backups.clear()
        return reverted

    def clear_backups(self) -> None:
        """Discard rollback history (call after tests pass)."""
        self._backups.clear()
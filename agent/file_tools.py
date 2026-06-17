"""Safe local file read/write for the agent's File Editing mode.

All operations are confined to a workspace root. Path traversal, symlink
escape, and oversized reads are blocked. Writes go through the PatchApplier
so they are previewable and atomic.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from agent.patcher import Patch, PatchApplier, make_patch
from utils.logger import get_logger

logger = get_logger(__name__)

MAX_READ_BYTES = 1_000_000          # 1MB
SKIP_DIRS = {".git", "__pycache__", ".venv", "node_modules", ".cache", "repo_index"}
TEXT_EXTS = {
    ".py", ".js", ".ts", ".tsx", ".jsx", ".go", ".rs", ".java", ".rb",
    ".md", ".txt", ".json", ".yaml", ".yml", ".toml", ".cfg", ".ini",
    ".html", ".css", ".sh", ".sql", "Dockerfile", "Makefile",
}


@dataclass(slots=True)
class FileNode:
    """A node in the workspace file tree."""

    path: str            # relative to workspace root
    is_dir: bool
    size: int = 0
    children: list["FileNode"] = field(default_factory=list)


class WorkspaceFiles:
    """Sandboxed file access rooted at a single workspace directory."""

    def __init__(self, root: str | Path = ".") -> None:
        self.root = Path(root).resolve()
        self.applier = PatchApplier(self.root)

    def _safe(self, rel_path: str) -> Path:
        target = (self.root / rel_path).resolve()
        try:
            target.relative_to(self.root)
        except ValueError as exc:
            raise ValueError(f"Path escapes workspace: {rel_path}") from exc
        return target

    def tree(self, max_entries: int = 500) -> FileNode:
        """Build a file tree, skipping noise dirs and following no symlinks."""
        root_node = FileNode(path=".", is_dir=True)
        count = 0

        def walk(directory: Path, node: FileNode) -> None:
            nonlocal count
            try:
                entries = sorted(
                    directory.iterdir(), key=lambda p: (p.is_file(), p.name)
                )
            except (PermissionError, OSError):
                return
            for entry in entries:
                if count >= max_entries:
                    return
                if entry.is_symlink():
                    continue
                if entry.name in SKIP_DIRS:
                    continue
                rel = str(entry.relative_to(self.root))
                if entry.is_dir():
                    child = FileNode(path=rel, is_dir=True)
                    node.children.append(child)
                    count += 1
                    walk(entry, child)
                elif entry.is_file():
                    node.children.append(
                        FileNode(path=rel, is_dir=False, size=entry.stat().st_size)
                    )
                    count += 1

        walk(self.root, root_node)
        return root_node

    def read(self, rel_path: str) -> str:
        """Read a workspace text file."""
        # Check symlink on the literal path BEFORE resolving, so a symlink that
        # points outside the workspace gives a clear "symlink" error rather than
        # the generic traversal error.
        literal = self.root / rel_path
        if literal.is_symlink():
            raise ValueError(f"Refusing to read symlink: {rel_path}")
        target = self._safe(rel_path)
        if not target.exists():
            raise FileNotFoundError(rel_path)
        if target.stat().st_size > MAX_READ_BYTES:
            raise ValueError(f"File too large to read: {rel_path}")
        return target.read_text(encoding="utf-8")

    def propose_write(self, rel_path: str, new_content: str, summary: str = "") -> Patch:
        """Build a Patch (preview) for writing new content — does NOT write."""
        return make_patch(rel_path, new_content, root=self.root, summary=summary)

    def apply_write(
        self, rel_path: str, new_content: str, run_tests: bool = False, test_code: str = ""
    ):
        """Apply a single-file write through the atomic PatchApplier."""
        patch = self.propose_write(rel_path, new_content)
        return self.applier.apply([patch], run_tests=run_tests, test_code=test_code)

    def flatten_tree(self, node: FileNode | None = None, acc: list[str] | None = None) -> list[str]:
        """Return a flat list of file paths (for selectboxes)."""
        node = node or self.tree()
        acc = acc if acc is not None else []
        for child in node.children:
            if child.is_dir:
                self.flatten_tree(child, acc)
            else:
                acc.append(child.path)
        return acc

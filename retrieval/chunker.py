"""Source-code chunking helpers."""

from __future__ import annotations

from dataclasses import dataclass, field

from config import settings


@dataclass(slots=True)
class CodeChunk:
    """A searchable unit of source code.

    The `repo` field tags which repository a chunk came from, enabling a single
    shared vector store to hold many repos and be searched across or scoped to
    specific ones. It defaults to "" so old pickles (which lack the field) still
    unpickle — see VectorStore.load for the backfill.
    """

    text: str
    start_line: int
    end_line: int
    chunk_type: str
    file_path: str
    language: str
    repo: str = ""


def _line_chunks(file_path: str, file_content: str, language: str, repo: str = "") -> list[CodeChunk]:
    lines = file_content.splitlines()
    chunks: list[CodeChunk] = []
    start = 0
    while start < len(lines):
        end = min(len(lines), start + max(1, settings.chunk_size // 80))
        text = "\n".join(lines[start:end])
        chunks.append(CodeChunk(text, start + 1, end, "module", file_path, language, repo))
        start = end
    return chunks or [CodeChunk("", 1, 1, "module", file_path, language, repo)]


def chunk_file(file_path: str, file_content: str, language: str, repo: str = "") -> list[CodeChunk]:
    """Split a source file into logical chunks.

    Tree-sitter is used when installed. The line-based fallback keeps tests and
    early development lightweight. `repo` tags each chunk with its source repo.
    """

    if language != "python":
        return _line_chunks(file_path, file_content, language, repo)

    try:
        import ast

        tree = ast.parse(file_content)
        lines = file_content.splitlines()
        chunks: list[CodeChunk] = []
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                start = node.lineno
                end = getattr(node, "end_lineno", node.lineno)
                kind = "class" if isinstance(node, ast.ClassDef) else "function"
                chunks.append(
                    CodeChunk("\n".join(lines[start - 1 : end]), start, end, kind, file_path, language, repo)
                )
        return chunks or _line_chunks(file_path, file_content, language, repo)
    except SyntaxError:
        return _line_chunks(file_path, file_content, language, repo)
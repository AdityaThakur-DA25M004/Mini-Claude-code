"""Python AST parser for Repository Intelligence.

PythonParser extracts symbols, imports, and call edges from a single .py file
in one AST pass. No Tree-sitter; no runtime tracing. Python 3.12 stdlib only.
"""

from __future__ import annotations

import ast
import time
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from agent.repository.exceptions import ParseError
from agent.repository.models import (
    CallEdge,
    ImportEdge,
    RepositoryFile,
    RepositorySymbol,
    SymbolKind,
)


@runtime_checkable
class ParserProvider(Protocol):
    """Injectable parsing strategy for RepositoryManager."""

    def parse_file(
        self,
        file_path: str,
        *,
        module_name: str = "",
        correlation_id: str = "",
    ) -> RepositoryFile: ...


class _CallVisitor(ast.NodeVisitor):
    """Single-pass visitor that records all Call nodes with their enclosing scope."""

    def __init__(self, module_name: str, file_path: str, correlation_id: str) -> None:
        self._module     = module_name
        self._file_path  = file_path
        self._corr_id    = correlation_id
        self._class_stack: list[str] = []
        self._fn_qualname = ""
        self.edges: list[CallEdge] = []

    # ── scope tracking ────────────────────────────────────────────────────────

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self._class_stack.append(node.name)
        self.generic_visit(node)
        self._class_stack.pop()

    def _enter_function(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        old_qualname = self._fn_qualname
        parts: list[str] = []
        if self._module:
            parts.append(self._module)
        parts.extend(self._class_stack)
        parts.append(node.name)
        self._fn_qualname = ".".join(p for p in parts if p)
        self.generic_visit(node)
        self._fn_qualname = old_qualname

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._enter_function(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._enter_function(node)

    # ── call extraction ───────────────────────────────────────────────────────

    def visit_Call(self, node: ast.Call) -> None:
        if not self._fn_qualname:
            self.generic_visit(node)
            return
        callee_name = ""
        is_method = False
        if isinstance(node.func, ast.Name):
            callee_name = node.func.id
        elif isinstance(node.func, ast.Attribute):
            callee_name = node.func.attr
            is_method = True
        if callee_name:
            self.edges.append(
                CallEdge(
                    caller_qualified_name=self._fn_qualname,
                    callee_name=callee_name,
                    file_path=self._file_path,
                    line=node.lineno,
                    is_method_call=is_method,
                    correlation_id=self._corr_id,
                )
            )
        self.generic_visit(node)


class PythonParser:
    """Extracts symbols, imports, and call edges from a Python source file."""

    def parse_file(
        self,
        file_path: str,
        *,
        module_name: str = "",
        correlation_id: str = "",
    ) -> RepositoryFile:
        """Parse *file_path* and return a :class:`RepositoryFile`.

        On I/O or syntax error the returned ``RepositoryFile`` has a non-empty
        ``parse_error`` field and empty ``symbols``/``imports``/``call_edges``.
        """
        path = Path(file_path)
        try:
            source = path.read_text(encoding="utf-8", errors="replace")
            size   = path.stat().st_size
        except OSError as exc:
            return RepositoryFile(
                file_path=file_path,
                module_name=module_name,
                parse_error=str(exc),
            )

        lines = source.splitlines()
        try:
            tree = ast.parse(source, filename=file_path)
        except SyntaxError as exc:
            return RepositoryFile(
                file_path=file_path,
                module_name=module_name,
                size_bytes=size,
                line_count=len(lines),
                parse_error=str(exc),
            )

        symbols = self._extract_symbols(tree, file_path, module_name, correlation_id, lines)
        imports = self._extract_imports(tree, file_path, module_name, correlation_id)
        call_edges = self._extract_calls(tree, file_path, module_name, correlation_id)

        return RepositoryFile(
            file_path=file_path,
            module_name=module_name,
            symbols=tuple(symbols),
            imports=tuple(imports),
            call_edges=tuple(call_edges),
            size_bytes=size,
            line_count=len(lines),
            parsed_at=time.time(),
        )

    # ── symbol extraction ─────────────────────────────────────────────────────

    def _extract_symbols(
        self,
        tree: ast.Module,
        file_path: str,
        module_name: str,
        correlation_id: str,
        lines: list[str],
    ) -> list[RepositorySymbol]:
        syms: list[RepositorySymbol] = []

        # Module-level symbol
        mod_doc = ast.get_docstring(tree) or ""
        syms.append(
            RepositorySymbol(
                name=module_name.split(".")[-1] if module_name else Path(file_path).stem,
                qualified_name=module_name or Path(file_path).stem,
                kind=SymbolKind.Module,
                file_path=file_path,
                line=1,
                docstring=mod_doc,
                is_public=True,
                correlation_id=correlation_id,
            )
        )

        for node in ast.iter_child_nodes(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                syms.append(
                    self._function_sym(node, module_name, file_path, correlation_id, parent=None)
                )
            elif isinstance(node, ast.ClassDef):
                syms.append(
                    self._class_sym(node, module_name, file_path, correlation_id)
                )
                for child in ast.iter_child_nodes(node):
                    if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        syms.append(
                            self._function_sym(
                                child, module_name, file_path, correlation_id, parent=node.name
                            )
                        )

        return syms

    def _function_sym(
        self,
        node: ast.FunctionDef | ast.AsyncFunctionDef,
        module_name: str,
        file_path: str,
        correlation_id: str,
        parent: str | None,
    ) -> RepositorySymbol:
        parts = [p for p in [module_name, parent, node.name] if p]
        qualname = ".".join(parts)
        kind = SymbolKind.Method if parent else SymbolKind.Function
        decorators = tuple(
            ast.unparse(d) for d in node.decorator_list  # type: ignore[arg-type]
        )
        return RepositorySymbol(
            name=node.name,
            qualified_name=qualname,
            kind=kind,
            file_path=file_path,
            line=node.lineno,
            end_line=getattr(node, "end_lineno", node.lineno),
            docstring=ast.get_docstring(node) or "",
            decorators=decorators,
            is_public=not node.name.startswith("_"),
            correlation_id=correlation_id,
        )

    def _class_sym(
        self,
        node: ast.ClassDef,
        module_name: str,
        file_path: str,
        correlation_id: str,
    ) -> RepositorySymbol:
        qualname = f"{module_name}.{node.name}" if module_name else node.name
        decorators = tuple(
            ast.unparse(d) for d in node.decorator_list  # type: ignore[arg-type]
        )
        return RepositorySymbol(
            name=node.name,
            qualified_name=qualname,
            kind=SymbolKind.Class,
            file_path=file_path,
            line=node.lineno,
            end_line=getattr(node, "end_lineno", node.lineno),
            docstring=ast.get_docstring(node) or "",
            decorators=decorators,
            is_public=not node.name.startswith("_"),
            correlation_id=correlation_id,
        )

    # ── import extraction ─────────────────────────────────────────────────────

    def _extract_imports(
        self,
        tree: ast.Module,
        file_path: str,
        module_name: str,
        correlation_id: str,
    ) -> list[ImportEdge]:
        edges: list[ImportEdge] = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    edges.append(
                        ImportEdge(
                            source_module=module_name,
                            target_module=alias.name,
                            alias=alias.asname or "",
                            is_from_import=False,
                            file_path=file_path,
                            line=node.lineno,
                            correlation_id=correlation_id,
                        )
                    )
            elif isinstance(node, ast.ImportFrom):
                target = node.module or ""
                names = tuple(
                    alias.name for alias in node.names if alias.name != "*"
                )
                edges.append(
                    ImportEdge(
                        source_module=module_name,
                        target_module=target,
                        is_from_import=True,
                        names=names,
                        file_path=file_path,
                        line=node.lineno,
                        correlation_id=correlation_id,
                    )
                )
        return edges

    # ── call extraction ───────────────────────────────────────────────────────

    def _extract_calls(
        self,
        tree: ast.Module,
        file_path: str,
        module_name: str,
        correlation_id: str,
    ) -> list[CallEdge]:
        visitor = _CallVisitor(module_name, file_path, correlation_id)
        visitor.visit(tree)
        return visitor.edges

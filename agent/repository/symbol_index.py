"""SymbolIndex: fast symbol lookup across a RepositorySnapshot."""

from __future__ import annotations

from agent.repository.models import (
    RepositorySnapshot,
    RepositorySymbol,
    SymbolReference,
)


class SymbolIndex:
    """Inverted index built from a :class:`RepositorySnapshot`.

    Supports three access patterns:
    - ``find_symbol(name)``       → all symbols with that simple name
    - ``find_definitions(qname)`` → single symbol by fully-qualified name
    - ``find_references(name)``   → import-based references to a symbol name
    """

    def __init__(self, snapshot: RepositorySnapshot) -> None:
        self._by_name:    dict[str, list[RepositorySymbol]] = {}
        self._by_qualname: dict[str, RepositorySymbol] = {}
        self._by_file:    dict[str, list[RepositorySymbol]] = {}
        self._build(snapshot)
        self._snapshot = snapshot

    def _build(self, snapshot: RepositorySnapshot) -> None:
        for rf in snapshot.files:
            for sym in rf.symbols:
                self._by_name.setdefault(sym.name, []).append(sym)
                self._by_qualname[sym.qualified_name] = sym
                self._by_file.setdefault(sym.file_path, []).append(sym)

    # ── public API ─────────────────────────────────────────────────────────────

    def find_symbol(self, name: str) -> list[RepositorySymbol]:
        """Return all symbols with the given simple name across the snapshot."""
        return list(self._by_name.get(name, []))

    def find_definitions(self, qualified_name: str) -> RepositorySymbol | None:
        """Return the single symbol matching the fully-qualified name, or None."""
        return self._by_qualname.get(qualified_name)

    def find_references(self, name: str) -> list[SymbolReference]:
        """Return import-based references: all ImportEdge entries that import *name*."""
        refs: list[SymbolReference] = []
        for rf in self._snapshot.files:
            for imp in rf.imports:
                if name in imp.names or imp.target_module.endswith(f".{name}"):
                    refs.append(
                        SymbolReference(
                            symbol_id=name,          # approximate: use name as id
                            file_path=rf.file_path,
                            line=imp.line,
                            context=f"from {imp.target_module} import {', '.join(imp.names)}",
                            correlation_id=imp.correlation_id,
                        )
                    )
        return refs

    def symbols_in_file(self, file_path: str) -> list[RepositorySymbol]:
        """Return all symbols defined in *file_path*."""
        return list(self._by_file.get(file_path, []))

    def all_symbols(self) -> list[RepositorySymbol]:
        """Return every symbol in the index."""
        return [sym for syms in self._by_name.values() for sym in syms]

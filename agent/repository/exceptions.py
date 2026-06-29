"""Repository Intelligence exception hierarchy."""

from __future__ import annotations


class RepositoryError(Exception):
    """Base class for all repository intelligence errors."""


class ParseError(RepositoryError):
    """Raised when a source file cannot be parsed."""


class SymbolNotFoundError(RepositoryError):
    """Raised when a symbol lookup returns no results."""

    def __init__(self, symbol_name: str) -> None:
        self.symbol_name = symbol_name
        super().__init__(f"Symbol not found: {symbol_name!r}")


class GraphBuildError(RepositoryError):
    """Raised when graph construction fails."""


class ImpactAnalysisError(RepositoryError):
    """Raised when impact analysis cannot be completed."""


class CacheError(RepositoryError):
    """Raised on cache store/retrieval failure."""


class RankingError(RepositoryError):
    """Raised when symbol ranking fails."""


class ManagerError(RepositoryError):
    """Raised by RepositoryManager for missing prerequisites."""

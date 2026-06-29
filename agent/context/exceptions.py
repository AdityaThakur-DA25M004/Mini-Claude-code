"""Exceptions raised by the Context Manager subsystem."""

from __future__ import annotations


class ContextError(Exception):
    """Base class for all context manager errors."""


class BudgetExceededError(ContextError):
    """Raised when content exceeds the allowed token budget and cannot be compressed."""

    def __init__(self, section: str, tokens: int, budget: int) -> None:
        self.section = section
        self.tokens = tokens
        self.budget = budget
        super().__init__(
            f"Section '{section}' uses {tokens} tokens, budget is {budget}"
        )


class ProviderError(ContextError):
    """Raised when a provider fails to supply content."""

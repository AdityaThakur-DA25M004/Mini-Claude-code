"""Review + test-generation wrapper over ``review/``."""

from __future__ import annotations

from typing import Any

from review.reviewer import Reviewer
from review.test_generator import TestGenerator


def review_code(code: str, language: str, *, context: str = "") -> Any:
    """Run a code review; returns the reviewer's Review result object."""
    return Reviewer().review(code, language, context=context)


def new_reviewer() -> Reviewer:
    """Return a fresh Reviewer (exposes ``last_cost`` after ``review``)."""
    return Reviewer()


def new_generator() -> TestGenerator:
    """Return a fresh TestGenerator (exposes ``total_cost`` after use)."""
    return TestGenerator()

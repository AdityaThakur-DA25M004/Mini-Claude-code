"""Centralized pricing and budget tracking for the evaluation framework.

Reuses utils/cost.py PRICING table so pricing is never duplicated. Adds
per-session accumulation and cross-session persistence via runs/summary.json.
"""

from __future__ import annotations

import json
from pathlib import Path

from config import settings
from utils.cost import PRICING, cost_for_tokens  # noqa: F401 (PRICING re-exported)

MAX_BUDGET_USD: float = 4.00
STOP_THRESHOLD_USD: float = 0.25


class PricingCalculator:
    """Estimates API cost and enforces the $4.00 evaluation budget.

    Cumulative spending is read from ``summary_path`` on construction so the
    budget persists across CLI invocations. ``record_run`` accumulates an
    in-session total that is flushed when the runner writes summary.json.
    """

    def __init__(
        self,
        *,
        max_budget: float = MAX_BUDGET_USD,
        stop_threshold: float = STOP_THRESHOLD_USD,
        summary_path: Path | None = None,
    ) -> None:
        self._max_budget = max_budget
        self._stop_threshold = stop_threshold
        self._summary_path = summary_path or Path("runs") / "summary.json"
        self._session_spent: float = 0.0

    # ── properties ─────────────────────────────────────────────────────────────

    @property
    def model(self) -> str:
        return getattr(settings, "anthropic_model", "claude-3-5-sonnet-latest")

    @property
    def max_budget(self) -> float:
        return self._max_budget

    @property
    def stop_threshold(self) -> float:
        return self._stop_threshold

    # ── cost estimation ────────────────────────────────────────────────────────

    def estimate_cost(self, input_tokens: int, output_tokens: int) -> float:
        """Return USD cost for the configured model."""
        return cost_for_tokens(self.model, input_tokens, output_tokens)

    # ── budget tracking ────────────────────────────────────────────────────────

    def _saved_total(self) -> float:
        """Total cost persisted in summary.json from previous sessions."""
        if not self._summary_path.exists():
            return 0.0
        try:
            data = json.loads(self._summary_path.read_text(encoding="utf-8"))
            return float(data.get("total_estimated_cost", 0.0))
        except Exception:
            return 0.0

    def cumulative_spent(self) -> float:
        return self._saved_total() + self._session_spent

    def remaining_budget(self) -> float:
        return max(0.0, self._max_budget - self.cumulative_spent())

    def can_run(self) -> bool:
        """Return True when remaining budget exceeds the stop threshold."""
        return self.remaining_budget() > self._stop_threshold

    def record_run(self, cost: float) -> None:
        """Accumulate cost for the current session."""
        self._session_spent += cost

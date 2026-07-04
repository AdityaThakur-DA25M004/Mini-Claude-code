"""Token-based cost estimation for Anthropic models.

Cost was previously always $0.00 in the Runs dashboard because no caller ever
computed it. This module derives a dollar cost from token usage so each run
records its real cost.

Prices are USD per 1,000,000 tokens (input / output), per Anthropic's public
rate card. Update PRICING if rates change.
"""

from __future__ import annotations

from typing import Any

# USD per 1M tokens: (input, output)
PRICING: dict[str, tuple[float, float]] = {
    "claude-opus-4-8": (5.00, 25.00),
    "claude-opus-4-7": (5.00, 25.00),
    "claude-opus-4-6": (5.00, 25.00),
    "claude-sonnet-4-6": (3.00, 15.00),
    "claude-sonnet-4-5": (3.00, 15.00),
    "claude-haiku-4-5": (1.00, 5.00),
    # legacy
    "claude-3-5-haiku": (1.00, 5.00),
    "claude-3-5-sonnet": (3.00, 15.00),
}

# Fallback when a model string isn't in the table — assume Sonnet-class pricing.
_DEFAULT = (3.00, 15.00)


def _rate_for(model: str) -> tuple[float, float]:
    model = (model or "").lower()
    # Exact match first
    if model in PRICING:
        return PRICING[model]
    # Prefix/substring match (handles dated suffixes like -20251001)
    for key, rate in PRICING.items():
        if model.startswith(key) or key in model:
            return rate
    return _DEFAULT


def cost_for_tokens(model: str, input_tokens: int, output_tokens: int) -> float:
    """Return USD cost for a given token count on a given model."""
    in_rate, out_rate = _rate_for(model)
    return (input_tokens / 1_000_000) * in_rate + (output_tokens / 1_000_000) * out_rate


def extract_usage(response: Any) -> tuple[int, int]:
    """Pull (input_tokens, output_tokens) from any common response shape.

    Handles:
      - Anthropic SDK: response.usage.input_tokens / output_tokens
      - LangChain AIMessage: response.usage_metadata['input_tokens'] / ...
      - LangChain response_metadata['usage'] dict
    Returns (0, 0) if usage can't be found.
    """
    if response is None:
        return 0, 0

    # Anthropic SDK Message
    usage = getattr(response, "usage", None)
    if usage is not None:
        in_t = getattr(usage, "input_tokens", None)
        out_t = getattr(usage, "output_tokens", None)
        if in_t is not None or out_t is not None:
            return int(in_t or 0), int(out_t or 0)

    # LangChain AIMessage.usage_metadata
    um = getattr(response, "usage_metadata", None)
    if isinstance(um, dict):
        return int(um.get("input_tokens", 0) or 0), int(um.get("output_tokens", 0) or 0)

    # LangChain response_metadata['usage']
    rm = getattr(response, "response_metadata", None)
    if isinstance(rm, dict):
        u = rm.get("usage") or {}
        if isinstance(u, dict):
            in_t = u.get("input_tokens", u.get("prompt_tokens", 0))
            out_t = u.get("output_tokens", u.get("completion_tokens", 0))
            return int(in_t or 0), int(out_t or 0)

    return 0, 0


def cost_from_response(model: str, response: Any) -> float:
    """Convenience: extract usage from a response and return its dollar cost."""
    in_t, out_t = extract_usage(response)
    return cost_for_tokens(model, in_t, out_t)


# ── Token / cost estimation helpers ──────────────────────────────────────────

def estimate_tokens(text: str) -> int:
    """Rough token count: ~4 characters per token (GPT/Claude heuristic)."""
    if not text:
        return 0
    return max(1, len(text) // 4)


class CostBreakdown:
    """Token counts and dollar cost for an input+output pair."""

    def __init__(self, input_tokens: int, output_tokens: int, cost_usd: float) -> None:
        self.input_tokens = input_tokens
        self.output_tokens = output_tokens
        self.cost_usd = cost_usd

    def __repr__(self) -> str:
        return (
            f"CostBreakdown(input={self.input_tokens}, "
            f"output={self.output_tokens}, cost=${self.cost_usd:.6f})"
        )


def estimate_cost(model: str, input_text: str, output_text: str) -> CostBreakdown:
    """Estimate cost for a model call given raw input and output text."""
    in_tok = estimate_tokens(input_text)
    out_tok = estimate_tokens(output_text)
    usd = cost_for_tokens(model, in_tok, out_tok)
    return CostBreakdown(input_tokens=in_tok, output_tokens=out_tok, cost_usd=usd)
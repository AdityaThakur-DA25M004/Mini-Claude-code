"""Deterministic token budgeting for the Context Manager.

No tokenizer dependency. Token counts are approximated from text length using
a configurable chars-per-token ratio (default 4, matching GPT-family averages).

Public API
----------
estimate(text, chars_per_token)    -> int   token count for a string
allocate(total, purpose)           -> TokenBudget   split total across sections
rebalance(budget, actual_usage)    -> TokenBudget   redistribute unused headroom
"""

from __future__ import annotations

import math
from typing import Any

from agent.context.models import ContextPurpose, TokenBudget

# Per-purpose allocation ratios: (system, conversation, retrieval, memory, user_request, reserved_output)
# Ratios sum to 1.0.
_RATIOS: dict[ContextPurpose, tuple[float, float, float, float, float, float]] = {
    ContextPurpose.Chat:      (0.10, 0.40, 0.25, 0.10, 0.10, 0.05),
    ContextPurpose.Planning:  (0.08, 0.20, 0.38, 0.10, 0.14, 0.10),
    ContextPurpose.Editing:   (0.08, 0.20, 0.33, 0.10, 0.19, 0.10),
    ContextPurpose.Review:    (0.08, 0.15, 0.43, 0.08, 0.16, 0.10),
    ContextPurpose.Testing:   (0.08, 0.20, 0.33, 0.10, 0.19, 0.10),
    ContextPurpose.Retrieval: (0.05, 0.10, 0.58, 0.05, 0.17, 0.05),
}

_DEFAULT_CHARS_PER_TOKEN: int = 4


def estimate(text: str, chars_per_token: int = _DEFAULT_CHARS_PER_TOKEN) -> int:
    """Approximate token count for *text* without a real tokenizer."""
    if not text:
        return 0
    return max(1, math.ceil(len(text) / chars_per_token))


def allocate(
    total: int,
    purpose: ContextPurpose = ContextPurpose.Chat,
    chars_per_token: int = _DEFAULT_CHARS_PER_TOKEN,
) -> TokenBudget:
    """Allocate *total* tokens across sections for the given purpose.

    Each section receives ``floor(total * ratio)``; any remainder from integer
    truncation is added to ``conversation`` (the largest, most compressible
    section) so the allocations sum exactly to ``total``.
    """
    ratios = _RATIOS.get(purpose, _RATIOS[ContextPurpose.Chat])
    sys_r, conv_r, ret_r, mem_r, usr_r, out_r = ratios

    sys_t  = math.floor(total * sys_r)
    conv_t = math.floor(total * conv_r)
    ret_t  = math.floor(total * ret_r)
    mem_t  = math.floor(total * mem_r)
    usr_t  = math.floor(total * usr_r)
    out_t  = math.floor(total * out_r)

    allocated = sys_t + conv_t + ret_t + mem_t + usr_t + out_t
    conv_t += total - allocated  # absorb rounding remainder

    return TokenBudget(
        total=total,
        system_prompt=sys_t,
        conversation=conv_t,
        retrieval=ret_t,
        memory=mem_t,
        user_request=usr_t,
        reserved_output=out_t,
    )


def rebalance(
    budget: TokenBudget,
    actual_usage: dict[str, int],
) -> TokenBudget:
    """Redistribute unused headroom from under-budget sections to over-budget ones.

    ``actual_usage`` maps section names (matching TokenBudget field names) to
    their actual token counts. Under-used capacity is collected and distributed
    proportionally to sections that exceed their allocation.

    The ``reserved_output`` section is never rebalanced (it is a hard reserve
    for the model's response).
    """
    sections = ("system_prompt", "conversation", "retrieval", "memory", "user_request")
    allocations = {s: getattr(budget, s) for s in sections}
    usage = {s: actual_usage.get(s, 0) for s in sections}

    surplus = sum(max(0, allocations[s] - usage[s]) for s in sections)
    deficit_sections = [s for s in sections if usage[s] > allocations[s]]

    if not deficit_sections or surplus == 0:
        # Nothing to rebalance.
        return budget

    total_deficit = sum(usage[s] - allocations[s] for s in deficit_sections)
    new_allocs: dict[str, int] = dict(allocations)

    for s in deficit_sections:
        share = (usage[s] - allocations[s]) / total_deficit
        new_allocs[s] = allocations[s] + math.floor(surplus * share)

    return budget.model_copy(update={
        "system_prompt": new_allocs["system_prompt"],
        "conversation":  new_allocs["conversation"],
        "retrieval":     new_allocs["retrieval"],
        "memory":        new_allocs["memory"],
        "user_request":  new_allocs["user_request"],
    })

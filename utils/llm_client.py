"""Unified LLM client routing to Anthropic or OpenAI based on model name.

This is what enables the multi-model leaderboard: a single
``generate(prompt, system, model)`` call works across providers.

Supported model prefixes
------------------------
- claude-*           → Anthropic SDK
- gpt-* / o1-* / o3-* / o4-* → OpenAI SDK
"""

from __future__ import annotations

from dataclasses import dataclass

from config import settings
from utils.cache import LLMCache
from utils.logger import get_logger
from utils.retry import retry_api

logger = get_logger(__name__)


@dataclass(slots=True)
class LLMResponse:
    """Normalised response from any provider."""

    text: str
    model: str
    input_tokens: int
    output_tokens: int
    provider: str  # "anthropic" | "openai"


def _is_openai(model: str) -> bool:
    return model.startswith(("gpt-", "o1-", "o3-", "o4-", "text-"))


def _is_anthropic(model: str) -> bool:
    return model.startswith("claude")


@retry_api()
def generate(
    prompt: str,
    system: str = "",
    model: str | None = None,
    max_tokens: int = 2048,
    cache: LLMCache | None = None,
) -> LLMResponse:
    """Generate a completion from the appropriate provider.

    Args:
        prompt: User message content.
        system: System prompt (optional).
        model: Model identifier. Defaults to settings.anthropic_model.
        max_tokens: Maximum tokens in the response.
        cache: Optional LLMCache instance; skips API call on hit.
    """
    resolved_model = model or settings.anthropic_model
    _cache = cache or LLMCache()

    cached = _cache.get(prompt, system, resolved_model)
    if cached:
        logger.debug("llm_client_cache_hit", model=resolved_model)
        return LLMResponse(
            text=cached,
            model=resolved_model,
            input_tokens=0,
            output_tokens=0,
            provider="cached",
        )

    if _is_openai(resolved_model):
        resp = _call_openai(prompt, system, resolved_model, max_tokens)
    elif _is_anthropic(resolved_model):
        resp = _call_anthropic(prompt, system, resolved_model, max_tokens)
    else:
        raise ValueError(
            f"Unknown model '{resolved_model}'. "
            "Prefix with 'claude-' for Anthropic or 'gpt-'/'o1-' for OpenAI."
        )

    _cache.set(prompt, system, resolved_model, resp.text)
    logger.info(
        "llm_client_response",
        model=resolved_model,
        provider=resp.provider,
        in_tokens=resp.input_tokens,
        out_tokens=resp.output_tokens,
    )
    return resp


def _call_anthropic(prompt: str, system: str, model: str, max_tokens: int) -> LLMResponse:
    if not settings.anthropic_api_key:
        raise RuntimeError("ANTHROPIC_API_KEY is not configured.")
    from anthropic import Anthropic

    # Pass base_url explicitly (the SDK treats None as "use the default host").
    # A dict-spread here defeats mypy's overload inference on Anthropic(...).
    base_url = getattr(settings, "anthropic_base_url", "")
    client = Anthropic(
        api_key=settings.anthropic_api_key,
        base_url=base_url or None,
    )
    kwargs: dict = dict(
        model=model,
        max_tokens=max_tokens,
        messages=[{"role": "user", "content": prompt}],
    )
    if system:
        kwargs["system"] = system
    msg = client.messages.create(**kwargs)
    text = "\n".join(
        block.text for block in msg.content if getattr(block, "type", "") == "text"
    )
    return LLMResponse(
        text=text.strip(),
        model=model,
        input_tokens=msg.usage.input_tokens,
        output_tokens=msg.usage.output_tokens,
        provider="anthropic",
    )


def _call_openai(prompt: str, system: str, model: str, max_tokens: int) -> LLMResponse:
    if not settings.openai_api_key:
        raise RuntimeError("OPENAI_API_KEY is not configured.")
    from openai import OpenAI
    from openai.types.chat import ChatCompletionMessageParam

    client = OpenAI(api_key=settings.openai_api_key)
    messages: list[ChatCompletionMessageParam] = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": prompt})
    resp = client.chat.completions.create(
        model=model,
        max_tokens=max_tokens,
        messages=messages,
    )
    text = resp.choices[0].message.content or ""
    usage = resp.usage
    return LLMResponse(
        text=text.strip(),
        model=model,
        input_tokens=usage.prompt_tokens if usage else 0,
        output_tokens=usage.completion_tokens if usage else 0,
        provider="openai",
    )

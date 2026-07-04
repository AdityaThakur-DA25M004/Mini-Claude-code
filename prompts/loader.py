"""Load versioned prompt YAML files from the prompts/ directory."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

try:
    import yaml  # type: ignore[import-untyped]
except ImportError:
    yaml = None


PROMPTS_DIR = Path(__file__).parent


@lru_cache(maxsize=16)
def load_prompt(name: str) -> dict[str, str]:
    """Load a prompt YAML by name (e.g. 'code_gen_v1').

    Returns a dict with at least a 'system' key.
    Falls back to a safe default when yaml is not installed or file is missing.
    """
    path = PROMPTS_DIR / f"{name}.yaml"
    if yaml is None or not path.exists():
        return {
            "name": name,
            "role": "fallback",
            "system": (
                "You are a senior software engineer. Return only code. "
                "Include docstrings, type hints, and edge-case handling."
            ),
        }
    with path.open(encoding="utf-8") as f:
        data = yaml.safe_load(f)
    return data if isinstance(data, dict) else {"system": str(data), "name": name}


def get_system_prompt(version: str | None = None) -> str:
    """Return the system prompt string for a given version name.

    Uses settings.prompt_version when version is None.
    """
    from config import settings

    v = version or settings.prompt_version
    return load_prompt(v).get("system", "")

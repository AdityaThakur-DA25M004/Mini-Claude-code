"""Execution modes — the axis the benchmark compares.

A *mode* is a named, hermetic combination of the ``ENABLE_*`` feature flags that
already gate the agent's optional subsystems (reasoning loop, repository advisor,
review agent, verification pipeline). Running the *same* task under different
modes isolates the contribution of each subsystem.

Modes are applied by mutating the shared ``config.settings`` singleton in place
inside a context manager and restoring the previous values on exit — the same
object every subsystem reads (`from config import settings`), so the override is
seen everywhere and nothing about the production wiring changes. The set is
**hermetic**: every flag in :data:`ALL_FLAGS` is forced to a definite value for
each mode (defaulting to ``False``), so a mode's result never leaks ambient
environment configuration.

Nothing here rewrites the subsystems — it only toggles the flags that already
exist.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field

# Every feature flag the benchmark controls. Any flag not named by a mode is
# forced False so each mode is a clean, reproducible configuration.
ALL_FLAGS: tuple[str, ...] = (
    "enable_reasoning_loop",
    "enable_repository_intelligence",
    "enable_repository_advisor",
    "enable_review_agent",
    "enable_review_agent_llm",
    "enable_verification_pipeline",
)


@dataclass(frozen=True)
class ExecutionMode:
    """A named benchmark configuration: which subsystems are enabled."""

    name: str
    description: str
    flags: dict[str, bool] = field(default_factory=dict)

    def resolved_flags(self) -> dict[str, bool]:
        """Return the full flag map, defaulting every unnamed flag to False."""
        return {flag: bool(self.flags.get(flag, False)) for flag in ALL_FLAGS}

    def enabled_flags(self) -> list[str]:
        return [f for f, on in self.resolved_flags().items() if on]


# ── The five modes the framework compares ───────────────────────────────────────

BASELINE = ExecutionMode(
    name="baseline",
    description="No optional subsystems — the raw Observe/Think/Act loop.",
    flags={},
)

REASONING_LOOP = ExecutionMode(
    name="reasoning_loop",
    description="Deterministic reasoning layer: observation, planner, confidence, "
    "evidence, semantic stagnation, reflection.",
    flags={"enable_reasoning_loop": True},
)

REPOSITORY_ADVISOR = ExecutionMode(
    name="repository_advisor",
    description="Reasoning loop plus the Repository Advisor actively steering "
    "planning from structural repo analysis.",
    flags={
        "enable_reasoning_loop": True,
        "enable_repository_intelligence": True,
        "enable_repository_advisor": True,
    },
)

REVIEW_AGENT = ExecutionMode(
    name="review_agent",
    description="Deterministic-first Review Agent gating completion of edits.",
    flags={"enable_review_agent": True},
)

FULL_PIPELINE = ExecutionMode(
    name="full_pipeline",
    description="Everything on: reasoning loop, repository advisor, and the "
    "seven-stage Verification Pipeline (with the Review Agent as stage 7).",
    flags={
        "enable_reasoning_loop": True,
        "enable_repository_intelligence": True,
        "enable_repository_advisor": True,
        "enable_review_agent": True,
        "enable_verification_pipeline": True,
    },
)

# Ordered registry (baseline first — it is the comparison reference).
MODES: dict[str, ExecutionMode] = {
    m.name: m
    for m in (BASELINE, REASONING_LOOP, REPOSITORY_ADVISOR, REVIEW_AGENT, FULL_PIPELINE)
}

# The mode all deltas/regressions are measured against.
BASELINE_MODE = BASELINE.name


def list_modes() -> list[ExecutionMode]:
    """Return all modes in registry (baseline first)."""
    return list(MODES.values())


def get_mode(name: str) -> ExecutionMode:
    """Look up a mode by name. Raises KeyError with a helpful message."""
    try:
        return MODES[name]
    except KeyError:
        raise KeyError(
            f"Unknown mode '{name}'. Known modes: {', '.join(MODES)}"
        ) from None


def resolve_modes(names: list[str] | None) -> list[ExecutionMode]:
    """Resolve a list of mode names (or ``None``/``["all"]`` → every mode)."""
    if not names or names == ["all"]:
        return list_modes()
    return [get_mode(n) for n in names]


@contextmanager
def apply_mode(mode: ExecutionMode, settings: object | None = None) -> Iterator[None]:
    """Apply *mode*'s flags to the live settings object, restoring on exit.

    Mutates in place so every module that did ``from config import settings``
    observes the override. All of :data:`ALL_FLAGS` are set (unnamed → False),
    then the prior values are restored even if the body raises.
    """
    if settings is None:
        from config import settings as _settings  # local import: keep module light

        settings = _settings

    resolved = mode.resolved_flags()
    previous: dict[str, object] = {}
    sentinel = object()
    for flag in ALL_FLAGS:
        previous[flag] = getattr(settings, flag, sentinel)
    try:
        for flag, value in resolved.items():
            setattr(settings, flag, value)
        yield
    finally:
        for flag, prev in previous.items():
            if prev is sentinel:
                continue
            try:
                setattr(settings, flag, prev)
            except Exception:  # pragma: no cover - defensive restore
                pass

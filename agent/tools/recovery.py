"""RecoveryHandler: generate a recovery strategy after a tool failure.

Recovery depends on the ToolFailure's error_type and retryable flag, and
optionally on the registry to find alternative tools.
"""

from __future__ import annotations

from agent.tools.exceptions import RecoveryError
from agent.tools.models import RecoveryAction, RecoveryStrategy, ToolCapabilityKind, ToolFailure


class RecoveryHandler:
    """Maps a :class:`ToolFailure` to a :class:`RecoveryStrategy`.

    Strategy selection rules (in priority order):
    1. ``policy_violation`` → Escalate (never retry or substitute).
    2. ``not_found`` → Alternative (look for a tool with same capability) or Escalate.
    3. ``timeout`` + retryable → Retry (once); otherwise Escalate.
    4. ``exception`` + retryable → Retry (once); otherwise Escalate.
    5. Default → Escalate.
    """

    def handle(
        self,
        failure: ToolFailure,
        registry: "ToolRegistry | None" = None,  # type: ignore[name-defined]  # noqa: F821
    ) -> RecoveryStrategy:
        """Return the :class:`RecoveryStrategy` for ``failure``.

        ``registry`` is optional; it is only consulted when an Alternative
        strategy is possible (i.e. ``error_type == "not_found"``).
        """
        et = failure.error_type

        if et == "policy_violation":
            return RecoveryStrategy(
                failure_id=failure.failure_id,
                action=RecoveryAction.Escalate,
                max_attempts=0,
                reason="Policy violation cannot be recovered by the orchestrator.",
            )

        if et == "not_found":
            return self._alternative_or_escalate(failure, registry)

        if et in ("timeout", "exception"):
            if failure.retryable:
                return RecoveryStrategy(
                    failure_id=failure.failure_id,
                    action=RecoveryAction.Retry,
                    max_attempts=1,
                    reason=f"Transient {et}; retrying once.",
                )
            return RecoveryStrategy(
                failure_id=failure.failure_id,
                action=RecoveryAction.Escalate,
                max_attempts=0,
                reason=f"Non-retryable {et}.",
            )

        return RecoveryStrategy(
            failure_id=failure.failure_id,
            action=RecoveryAction.Escalate,
            max_attempts=0,
            reason=f"Unknown error type '{et}'; escalating.",
        )

    # ── internals ─────────────────────────────────────────────────────────────

    @staticmethod
    def _alternative_or_escalate(
        failure: ToolFailure,
        registry: "ToolRegistry | None",  # type: ignore[name-defined]  # noqa: F821
    ) -> RecoveryStrategy:
        """Try to find an alternative tool with the same capability."""
        if registry is None:
            return RecoveryStrategy(
                failure_id=failure.failure_id,
                action=RecoveryAction.Escalate,
                max_attempts=0,
                reason="Tool not found and no registry available for alternative lookup.",
            )

        from agent.tools.capabilities import BUILT_IN_CAPABILITIES
        own_kinds = BUILT_IN_CAPABILITIES.get(failure.tool_name, ())
        for kind in own_kinds:
            candidates = registry.lookup_by_capability(kind)
            for alt in candidates:
                if alt.name != failure.tool_name:
                    return RecoveryStrategy(
                        failure_id=failure.failure_id,
                        action=RecoveryAction.Alternative,
                        alternative_tool=alt.name,
                        max_attempts=1,
                        reason=(
                            f"Tool '{failure.tool_name}' not found; "
                            f"trying alternative '{alt.name}'."
                        ),
                    )

        return RecoveryStrategy(
            failure_id=failure.failure_id,
            action=RecoveryAction.Escalate,
            max_attempts=0,
            reason=(
                f"Tool '{failure.tool_name}' not found and no alternative "
                "with compatible capability exists."
            ),
        )

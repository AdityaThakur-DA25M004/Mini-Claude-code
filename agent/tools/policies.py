"""Tool policies and policy enforcement.

Policies are checked before every execution.  The default policy is fully
permissive so enabling the orchestrator never breaks existing tools.
Custom policies can be registered per tool name.
"""

from __future__ import annotations

import time
import uuid
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from agent.tools.exceptions import PolicyViolationError
from agent.tools.models import ToolInvocation


class ToolPolicy(BaseModel):
    """Immutable execution policy for a tool.

    ``max_execution_time_s = 0.0`` means unlimited (no timeout).
    """

    model_config = ConfigDict(frozen=True)

    policy_id:               str = Field(default_factory=lambda: "policy_" + uuid.uuid4().hex[:8])
    tool_name:               str = "*"   # "*" = default policy
    allow_filesystem_write:  bool = True
    allow_network:           bool = True
    allow_shell:             bool = True
    sandbox_required:        bool = False
    max_execution_time_s:    float = 0.0   # 0 = unlimited
    requires_approval:       bool = False
    created_at:              float = Field(default_factory=time.time)
    schema_version:          int = 1


# Fully permissive default — matches the pre-Phase-5 behaviour exactly.
DEFAULT_POLICY: ToolPolicy = ToolPolicy(
    policy_id="policy_default",
    tool_name="*",
    allow_filesystem_write=True,
    allow_network=True,
    allow_shell=True,
    sandbox_required=False,
    max_execution_time_s=0.0,
    requires_approval=False,
)

# Per-tool overrides.  Empty by default — every tool gets the default policy.
# Operators can add entries here or via ToolRegistry.register(..., policy=...).
BUILT_IN_POLICIES: dict[str, ToolPolicy] = {}


class PolicyEnforcer:
    """Checks a ToolPolicy before execution; raises PolicyViolationError if blocked."""

    def enforce(
        self,
        tool_name: str,
        invocation: ToolInvocation,
        policy: ToolPolicy,
    ) -> None:
        """Raise :class:`PolicyViolationError` if the invocation violates ``policy``.

        Phase 5 enforces only the ``requires_approval`` gate.  The other fields
        (allow_filesystem_write, allow_network, allow_shell, sandbox_required) are
        stored for future enforcement and surfaced in events.
        """
        if policy.requires_approval:
            raise PolicyViolationError(
                f"Tool '{tool_name}' (invocation {invocation.invocation_id}) "
                "requires explicit approval before execution."
            )

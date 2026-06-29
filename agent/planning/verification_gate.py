"""VerificationGate: stub that determines whether a plan can continue.

The real Verification subsystem comes in a later phase. This stub implements
the four-outcome decision from the Architecture V2.1 spec based solely on
the Reflection result.

Decisions:
  continue  — plan succeeded; proceed to the next step.
  retry     — partial failure; a revised plan may recover.
  abort     — total failure; no point retrying.
  escalate  — ambiguous outcome; needs human or higher-level resolver.
"""

from __future__ import annotations

import time

from agent.planning.models import ExecutionPlan, PlannerDecision, Reflection

CONTINUE  = "continue"
RETRY     = "retry"
ABORT     = "abort"
ESCALATE  = "escalate"


class VerificationGate:
    """Stub verification gate — determines next action from Reflection alone."""

    def evaluate(
        self,
        reflection: Reflection,
        plan: ExecutionPlan,
    ) -> PlannerDecision:
        decision = self._decide(reflection)
        return PlannerDecision(
            correlation_id=plan.correlation_id,
            plan_id=plan.plan_id,
            decision=decision,
            reason=self._reason(decision, reflection),
            created_at=time.time(),
        )

    def _decide(self, reflection: Reflection) -> str:
        if reflection.succeeded:
            return CONTINUE
        total = (
            reflection.tasks_completed
            + reflection.tasks_failed
            + reflection.tasks_skipped
        )
        if total == 0:
            return CONTINUE  # no tasks → trivially done
        if reflection.should_revise_plan:
            return RETRY
        if reflection.tasks_failed == total:
            return ABORT
        return ESCALATE

    def _reason(self, decision: str, reflection: Reflection) -> str:
        if decision == CONTINUE:
            return "All tasks completed successfully."
        if decision == RETRY:
            return f"{reflection.tasks_failed} task(s) failed; plan revision may recover."
        if decision == ABORT:
            return "All tasks failed; aborting."
        return "Ambiguous outcome; escalating for human review."

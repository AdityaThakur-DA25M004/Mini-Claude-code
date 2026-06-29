"""Run lifecycle state machine — pure, no I/O.

Encodes the legal transition graph from docs/architecture_review_v2_1.md as data
(:data:`TRANSITIONS`) plus three layered rules:

  * any active state -> Paused
  * Paused -> the state it was paused from (``paused_from``)
  * any active state -> Cancelled

Terminal states (Completed, Failed, Cancelled) have no outgoing transitions.
The RunManager reuses :func:`assert_transition` to enforce legality.
"""

from __future__ import annotations

from agent.run_manager.models import RunState

# Base transition table copied verbatim from the architecture review. Pause,
# resume, and cancel rules are layered on top in is_valid_transition() so they
# do not have to be repeated for every state.
TRANSITIONS: dict[RunState, frozenset[RunState]] = {
    RunState.Pending: frozenset({RunState.Planning}),
    RunState.Planning: frozenset(
        {RunState.Retrieving, RunState.WaitingApproval, RunState.Editing, RunState.Failed}
    ),
    RunState.Retrieving: frozenset({RunState.Planning, RunState.Editing, RunState.Failed}),
    RunState.WaitingApproval: frozenset(
        {RunState.Planning, RunState.Editing, RunState.Cancelled}
    ),
    RunState.Editing: frozenset({RunState.Testing, RunState.Reviewing, RunState.Failed}),
    RunState.Testing: frozenset(
        {RunState.Editing, RunState.Reviewing, RunState.Verifying, RunState.Failed}
    ),
    RunState.Reviewing: frozenset({RunState.Editing, RunState.Verifying, RunState.Failed}),
    RunState.Verifying: frozenset({RunState.Completed, RunState.Planning, RunState.Failed}),
    RunState.Paused: frozenset(),  # resolved dynamically via paused_from
    RunState.Completed: frozenset(),
    RunState.Failed: frozenset(),
    RunState.Cancelled: frozenset(),
}

TERMINAL_STATES: frozenset[RunState] = frozenset(
    {RunState.Completed, RunState.Failed, RunState.Cancelled}
)

# Active = can make forward progress (everything that isn't terminal or paused).
ACTIVE_STATES: frozenset[RunState] = frozenset(
    state for state in RunState if state not in TERMINAL_STATES and state is not RunState.Paused
)


class InvalidTransitionError(ValueError):
    """Raised when a requested state transition is not permitted."""

    def __init__(self, frm: RunState, to: RunState) -> None:
        self.frm = frm
        self.to = to
        super().__init__(f"Illegal run state transition: {frm.value} -> {to.value}")


def is_valid_transition(
    frm: RunState, to: RunState, *, paused_from: RunState | None = None
) -> bool:
    """Return True if transitioning from ``frm`` to ``to`` is legal.

    ``paused_from`` is consulted only when resuming (``frm`` is Paused): the run
    may return to whatever active state it paused from.
    """
    if frm in TERMINAL_STATES:
        return False
    if to is frm:
        return False
    if frm is RunState.Paused:
        # Resume: only back to the recorded active state.
        return to is not None and to == paused_from and to in ACTIVE_STATES
    # Pause / cancel are allowed from any active state.
    if to is RunState.Paused or to is RunState.Cancelled:
        return frm in ACTIVE_STATES
    return to in TRANSITIONS.get(frm, frozenset())


def assert_transition(
    frm: RunState, to: RunState, *, paused_from: RunState | None = None
) -> None:
    """Raise :class:`InvalidTransitionError` if the transition is illegal."""
    if not is_valid_transition(frm, to, paused_from=paused_from):
        raise InvalidTransitionError(frm, to)

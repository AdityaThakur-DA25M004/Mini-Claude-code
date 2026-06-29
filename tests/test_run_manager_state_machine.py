"""Tests for the Run Manager state machine."""

from __future__ import annotations

import pytest

from agent.run_manager.models import RunState
from agent.run_manager.state_machine import (
    ACTIVE_STATES,
    TERMINAL_STATES,
    TRANSITIONS,
    InvalidTransitionError,
    assert_transition,
    is_valid_transition,
)

# Every legal edge declared in the base table.
_LEGAL_EDGES = [(frm, to) for frm, tos in TRANSITIONS.items() for to in tos]


class TestLegalTransitions:
    @pytest.mark.parametrize("frm,to", _LEGAL_EDGES)
    def test_table_edges_are_valid(self, frm: RunState, to: RunState) -> None:
        assert is_valid_transition(frm, to)

    def test_pause_from_every_active_state(self) -> None:
        for state in ACTIVE_STATES:
            assert is_valid_transition(state, RunState.Paused)

    def test_cancel_from_every_active_state(self) -> None:
        for state in ACTIVE_STATES:
            assert is_valid_transition(state, RunState.Cancelled)

    def test_resume_back_to_paused_from(self) -> None:
        assert is_valid_transition(
            RunState.Paused, RunState.Editing, paused_from=RunState.Editing
        )


class TestIllegalTransitions:
    @pytest.mark.parametrize(
        "frm,to",
        [
            (RunState.Pending, RunState.Editing),     # skips Planning
            (RunState.Pending, RunState.Completed),
            (RunState.Planning, RunState.Completed),  # must go through Verifying
            (RunState.Editing, RunState.Completed),
            (RunState.Completed, RunState.Planning),  # terminal has no exits
            (RunState.Failed, RunState.Planning),
            (RunState.Cancelled, RunState.Planning),
        ],
    )
    def test_illegal_pairs_rejected(self, frm: RunState, to: RunState) -> None:
        assert not is_valid_transition(frm, to)
        with pytest.raises(InvalidTransitionError):
            assert_transition(frm, to)

    def test_no_self_transition(self) -> None:
        assert not is_valid_transition(RunState.Editing, RunState.Editing)

    def test_resume_to_wrong_state_rejected(self) -> None:
        assert not is_valid_transition(
            RunState.Paused, RunState.Testing, paused_from=RunState.Editing
        )

    def test_resume_without_paused_from_rejected(self) -> None:
        assert not is_valid_transition(RunState.Paused, RunState.Editing)

    def test_terminal_states_have_no_exits(self) -> None:
        for terminal in TERMINAL_STATES:
            for to in RunState:
                assert not is_valid_transition(terminal, to)


class TestStructure:
    def test_terminal_states(self) -> None:
        assert TERMINAL_STATES == {
            RunState.Completed, RunState.Failed, RunState.Cancelled
        }

    def test_active_excludes_terminal_and_paused(self) -> None:
        assert RunState.Paused not in ACTIVE_STATES
        assert not (ACTIVE_STATES & TERMINAL_STATES)
        assert RunState.Pending in ACTIVE_STATES

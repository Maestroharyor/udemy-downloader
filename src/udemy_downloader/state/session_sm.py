"""Session lifecycle (spec §12.1)."""

from __future__ import annotations

from enum import StrEnum

from udemy_downloader.state.machine import StateMachine, Transition


class SessionStates(StrEnum):
    UNVERIFIED = "unverified"
    ACTIVE = "active"
    SUSPECT = "suspect"
    EXPIRED = "expired"
    REMOVED = "removed"


class SessionSM(StateMachine[SessionStates]):
    transitions = frozenset(
        {
            Transition(SessionStates.UNVERIFIED, SessionStates.ACTIVE, "validate_ok"),
            Transition(SessionStates.UNVERIFIED, SessionStates.SUSPECT, "validate_fail"),
            Transition(SessionStates.ACTIVE, SessionStates.SUSPECT, "validate_fail"),
            Transition(SessionStates.SUSPECT, SessionStates.ACTIVE, "user_reauth"),
            Transition(
                SessionStates.SUSPECT, SessionStates.EXPIRED, "validate_fail_persistent"
            ),
            Transition(SessionStates.SUSPECT, SessionStates.EXPIRED, "user_delete"),
            Transition(SessionStates.ACTIVE, SessionStates.EXPIRED, "user_delete"),
            Transition(SessionStates.EXPIRED, SessionStates.REMOVED, "user_delete"),
        }
    )
    terminal = frozenset({SessionStates.REMOVED})

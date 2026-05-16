"""Queue item lifecycle (spec §12.2).

Cancelled is terminal — re-queue creates a new item, not a state flip on the
old one. Failed → pending requires the explicit "retry" trigger; a new claim
cannot start from failed.
"""

from __future__ import annotations

from enum import StrEnum

from udemy_downloader.state.machine import StateMachine, Transition


class QueueStates(StrEnum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    PAUSED = "paused"
    FAILED = "failed"
    CANCELLED = "cancelled"


class QueueSM(StateMachine[QueueStates]):
    transitions = frozenset(
        {
            Transition(QueueStates.PENDING, QueueStates.IN_PROGRESS, "claim"),
            Transition(QueueStates.IN_PROGRESS, QueueStates.COMPLETED, "complete"),
            Transition(QueueStates.IN_PROGRESS, QueueStates.PAUSED, "pause"),
            Transition(QueueStates.IN_PROGRESS, QueueStates.FAILED, "fail"),
            Transition(QueueStates.IN_PROGRESS, QueueStates.CANCELLED, "cancel"),
            Transition(QueueStates.PAUSED, QueueStates.PENDING, "resume"),
            Transition(QueueStates.FAILED, QueueStates.PENDING, "retry"),
        }
    )
    # Cancelled is terminal: re-queueing creates a new row rather than flipping
    # state. Completed is obviously terminal.
    terminal = frozenset({QueueStates.COMPLETED, QueueStates.CANCELLED})

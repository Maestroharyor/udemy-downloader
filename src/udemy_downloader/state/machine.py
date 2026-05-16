"""Generic state machine — single sanctioned mutation path.

Spec §12. Subclasses declare a `transitions` set and a `terminal` set. The
`transition()` classmethod is the only way state changes; repositories call it
inside their write-scope, no caller bypasses it.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any, ClassVar


class InvalidTransition(RuntimeError):
    """Raised when a caller attempts a transition not declared by the SM."""


@dataclass(frozen=True)
class Transition[E: Enum]:
    src: E
    dst: E
    trigger: str


class StateMachine[E: Enum]:
    # Subclasses substitute their state type; we erase to Enum here for the
    # generic base. Concrete subclasses constrain via the type parameter.
    transitions: ClassVar[frozenset[Transition[Any]]] = frozenset()
    terminal: ClassVar[frozenset[Any]] = frozenset()

    @classmethod
    def transition(cls, current: E, trigger: str) -> E:
        if current in cls.terminal:
            raise InvalidTransition(f"{current} is terminal; cannot transition via {trigger!r}")
        for t in cls.transitions:
            if t.src == current and t.trigger == trigger:
                return t.dst  # type: ignore[no-any-return]
        raise InvalidTransition(
            f"no transition declared from {current} via {trigger!r}"
        )

    @classmethod
    def triggers(cls) -> set[str]:
        return {t.trigger for t in cls.transitions}

    @classmethod
    def is_terminal(cls, state: E) -> bool:
        return state in cls.terminal

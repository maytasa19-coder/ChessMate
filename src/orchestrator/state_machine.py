"""Explicit game finite-state machine with validated, timestamped transitions."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from typing import Any

from src.core.errors import ChessRobotError


class GamePhase(str, Enum):
    InitAndCalibrate = "InitAndCalibrate"
    WaitHumanMove = "WaitHumanMove"
    ValidateHumanMove = "ValidateHumanMove"
    EngineThink = "EngineThink"
    PlanAndExecute = "PlanAndExecute"
    VerifyBoard = "VerifyBoard"
    Recover = "Recover"
    HumanHelp = "HumanHelp"
    GameOver = "GameOver"


class InvalidTransitionError(ChessRobotError):
    """Raised when a game phase transition is not allowed by the FSM."""


@dataclass(frozen=True)
class StateEvent:
    timestamp: datetime
    previous: GamePhase
    current: GamePhase
    name: str
    details: Any = None


_ALLOWED_TRANSITIONS: dict[GamePhase, frozenset[GamePhase]] = {
    GamePhase.InitAndCalibrate: frozenset({
        GamePhase.WaitHumanMove,
        GamePhase.EngineThink,
        GamePhase.HumanHelp,
        GamePhase.GameOver,
    }),
    GamePhase.WaitHumanMove: frozenset({
        GamePhase.ValidateHumanMove,
        GamePhase.HumanHelp,
        GamePhase.GameOver,
    }),
    GamePhase.ValidateHumanMove: frozenset({
        GamePhase.WaitHumanMove,
        GamePhase.EngineThink,
        GamePhase.GameOver,
        GamePhase.HumanHelp,
    }),
    GamePhase.EngineThink: frozenset({
        GamePhase.PlanAndExecute,
        GamePhase.Recover,
        GamePhase.HumanHelp,
        GamePhase.GameOver,
    }),
    GamePhase.PlanAndExecute: frozenset({
        GamePhase.VerifyBoard,
        GamePhase.Recover,
        GamePhase.HumanHelp,
    }),
    GamePhase.VerifyBoard: frozenset({
        GamePhase.WaitHumanMove,
        GamePhase.Recover,
        GamePhase.GameOver,
        GamePhase.HumanHelp,
    }),
    GamePhase.Recover: frozenset({
        GamePhase.PlanAndExecute,
        GamePhase.VerifyBoard,
        GamePhase.HumanHelp,
        GamePhase.GameOver,
    }),
    GamePhase.HumanHelp: frozenset(),
    GamePhase.GameOver: frozenset(),
}


class GameStateMachine:
    """Own the current phase and immutable transition-event history."""

    def __init__(self) -> None:
        self.current = GamePhase.InitAndCalibrate
        self.events: list[StateEvent] = []

    @property
    def state(self) -> GamePhase:
        return self.current

    def transition(self, target: GamePhase | str, name: str, details: Any = None) -> StateEvent:
        try:
            next_phase = target if isinstance(target, GamePhase) else GamePhase(target)
        except (TypeError, ValueError) as exc:
            raise InvalidTransitionError(f"Unknown game phase: {target!r}") from exc
        if next_phase not in _ALLOWED_TRANSITIONS[self.current]:
            raise InvalidTransitionError(
                f"Transition {self.current.value} -> {next_phase.value} is not allowed"
            )
        event = StateEvent(datetime.now(timezone.utc), self.current, next_phase, str(name), details)
        self.current = next_phase
        self.events.append(event)
        return event


__all__ = ["GamePhase", "GameStateMachine", "StateEvent", "InvalidTransitionError"]

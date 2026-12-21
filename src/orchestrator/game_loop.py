"""Dependency-injected game loop coordinating human, engine, robot, and vision."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import replace
import math
import time
from typing import Any

from src.core.config import AppConfig, CalibrationData
from src.core.errors import ChessRobotError, IllegalMoveError
from src.core.types import BoardState, ChessMove, Color, Pose2D, RobotCommand, StandingZone
from src.chess_engine.engine import ChessEngine
from src.chess_engine.game_state import GameState
from src.hardware.base_robot import BaseRobot
from src.motion_planner.planner import plan_move
from .state_machine import GamePhase, GameStateMachine

VisionMoveCallback = Callable[[GameState], str | ChessMove | None]
VerificationCallback = Callable[[BoardState], bool | BoardState]
StabilityCallback = Callable[[], bool | None]
RecoveryCallback = Callable[[Exception, int], bool]
PlannerCallback = Callable[..., tuple[RobotCommand, ...]]


class GameLoop:
    """Run alternating human/engine turns with one bounded recovery retry."""

    def __init__(
        self,
        robot: BaseRobot,
        engine: ChessEngine,
        config: AppConfig,
        calibration: CalibrationData,
        *,
        game_state: GameState | None = None,
        robot_color: Color | str | None = None,
        vision_move_callback: VisionMoveCallback | None = None,
        verification_callback: VerificationCallback | None = None,
        stability_callback: StabilityCallback | None = None,
        recovery_callback: RecoveryCallback | None = None,
        planner: PlannerCallback = plan_move,
        planner_options: Mapping[str, Any] | None = None,
        engine_time_limit_s: float = 1.0,
        cooldown_s: float = 0.25,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        if not isinstance(robot, BaseRobot):
            raise TypeError("robot must implement BaseRobot")
        if not isinstance(engine, ChessEngine):
            raise TypeError("engine must implement ChessEngine")
        self.robot = robot
        self.engine = engine
        self.calibration = calibration
        self.game_state = game_state if game_state is not None else GameState()
        if robot_color is None:
            self.robot_color = Color.WHITE if config.robot_plays_white else Color.BLACK
        else:
            try:
                self.robot_color = robot_color if isinstance(robot_color, Color) else Color(robot_color)
            except (TypeError, ValueError) as exc:
                raise ValueError("robot_color must be white or black") from exc
        self.config = replace(config, robot_plays_white=(self.robot_color is Color.WHITE))
        if (isinstance(engine_time_limit_s, bool) or not isinstance(engine_time_limit_s, (int, float))
                or not math.isfinite(engine_time_limit_s) or engine_time_limit_s <= 0):
            raise ValueError("engine_time_limit_s must be positive")
        if (isinstance(cooldown_s, bool) or not isinstance(cooldown_s, (int, float))
                or not math.isfinite(cooldown_s) or cooldown_s < 0):
            raise ValueError("cooldown_s must be non-negative")
        self.vision_move_callback = vision_move_callback
        self.verification_callback = verification_callback
        self.stability_callback = stability_callback
        self.recovery_callback = recovery_callback
        self.planner = planner
        self.planner_options = dict(planner_options or {})
        self.engine_time_limit_s = float(engine_time_limit_s)
        self.cooldown_s = float(cooldown_s)
        self.sleep_fn = sleep_fn
        self.machine = GameStateMachine()
        self._closed = False
        self._quit_requested = False

    @property
    def state(self) -> GamePhase:
        return self.machine.state

    @property
    def event_log(self):
        return self.machine.events

    @property
    def quit_requested(self) -> bool:
        return self._quit_requested

    def _transition(self, state: GamePhase, event: str, details: Any = None) -> None:
        self.machine.transition(state, event, details)

    def _human_move(self, trigger: str, input_fn: Callable[[str], str]) -> str | None:
        if trigger == "cli":
            try:
                return input_fn("Your move (UCI; estop/quit): ").strip()
            except (EOFError, KeyboardInterrupt):
                return "quit"
        if self.vision_move_callback is None:
            raise ChessRobotError("Vision turn trigger selected but no vision callback is configured")
        detected = self.vision_move_callback(self.game_state)
        if isinstance(detected, ChessMove):
            return detected.uci
        if detected is None:
            return None
        if not isinstance(detected, str):
            raise ChessRobotError("Vision callback must return UCI, ChessMove, or None")
        return detected.strip()

    def _verify(self, expected: BoardState) -> bool:
        if self.stability_callback is not None:
            stable = self.stability_callback()
            if stable is False:
                return False
        if self.verification_callback is None:
            # Without camera verification, only command execution/model state
            # are known; keep the offline/mock loop usable and log that limitation.
            return True
        observed = self.verification_callback(expected)
        if isinstance(observed, BoardState):
            return (observed.occupancy == expected.occupancy
                    and (observed.pieces is None or expected.pieces is None
                         or observed.pieces == expected.pieces))
        return observed is True

    def _recover(self, error: Exception, attempt: int, verification_failure: bool) -> bool:
        if self.recovery_callback is not None:
            try:
                return bool(self.recovery_callback(error, attempt))
            except Exception:
                return False
        # A board mismatch after a completed, deterministic command list is safe
        # to re-run once in simulation. Hardware failures require an explicit
        # recovery policy because the physical pose may be unknown.
        return verification_failure and isinstance(self.robot, BaseRobot)

    def _planner_context(self) -> dict[str, Any]:
        context = dict(self.planner_options)
        current_zone = getattr(self.robot, "current_zone", None)
        if isinstance(current_zone, StandingZone):
            context.setdefault("current_zone", current_zone)
        chassis_pose = getattr(self.robot, "chassis_pose", None)
        if isinstance(chassis_pose, Pose2D):
            context.setdefault("current_chassis_pose", chassis_pose)
        return context

    def _execute_robot_move(self) -> bool:
        """Choose, plan, execute, verify, then commit one engine move."""
        try:
            uci = self.engine.best_move(self.game_state.fen(), self.engine_time_limit_s)
            move = self.game_state.to_chess_move(uci)
        except Exception as exc:
            self._transition(GamePhase.HumanHelp, "engine_move_failed", str(exc))
            return False

        expected_state = self.game_state.copy()
        expected_state.push(move.uci)
        expected_board = expected_state.expected_occupancy()
        last_error: Exception = RuntimeError("Move execution failed")
        verification_failure = False

        for attempt in range(2):
            self._transition(GamePhase.PlanAndExecute, "plan_and_execute", {
                "uci": move.uci,
                "attempt": attempt + 1,
            })
            try:
                commands = self.planner(move, self.config, self.calibration, **self._planner_context())
                for command in commands:
                    self.robot.execute(command)
            except Exception as exc:
                last_error = exc
                verification_failure = False
                self._transition(GamePhase.Recover, "execution_failed", str(exc))
                if attempt == 0 and self._recover(exc, attempt + 1, False):
                    continue
                self._transition(GamePhase.HumanHelp, "recovery_exhausted", str(exc))
                return False

            self._transition(GamePhase.VerifyBoard, "verify_board", {"uci": move.uci})
            try:
                verified = self._verify(expected_board)
            except Exception as exc:
                verified = False
                last_error = exc
            if verified:
                self.game_state.push(move.uci)
                return True

            last_error = RuntimeError("Post-move board verification failed")
            verification_failure = True
            self._transition(GamePhase.Recover, "verification_failed", str(last_error))
            if attempt == 0 and self._recover(last_error, attempt + 1, True):
                continue
            self._transition(GamePhase.HumanHelp, "recovery_exhausted", str(last_error))
            return False
        return False

    def _process_human_move(self, uci: str, output_fn: Callable[[str], None]) -> bool:
        self._transition(GamePhase.ValidateHumanMove, "validate_human_move", uci)
        try:
            move = self.game_state.to_chess_move(uci)
            self.game_state.push(move.uci)
        except IllegalMoveError as exc:
            output_fn(f"Illegal move: {exc}")
            self._transition(GamePhase.WaitHumanMove, "human_move_rejected", str(exc))
            return False
        if self.game_state.is_game_over():
            self._transition(GamePhase.GameOver, "human_ended_game", self.game_state.result())
            return True
        self._transition(GamePhase.EngineThink, "human_move_accepted", move.uci)
        return True

    def run(
        self,
        *,
        turn_trigger: str = "cli",
        input_fn: Callable[[str], str] = input,
        output_fn: Callable[[str], None] = print,
        max_engine_moves: int | None = None,
        vision_poll_interval_s: float = 0.1,
    ) -> GameState:
        """Run until game over, human help/quit, or the requested move count."""
        if turn_trigger not in ("cli", "vision"):
            raise ValueError("turn_trigger must be 'cli' or 'vision'")
        if (isinstance(vision_poll_interval_s, bool)
                or not isinstance(vision_poll_interval_s, (int, float))
                or not math.isfinite(vision_poll_interval_s) or vision_poll_interval_s < 0):
            raise ValueError("vision_poll_interval_s must be non-negative")
        if max_engine_moves is not None and (type(max_engine_moves) is not int or max_engine_moves < 1):
            raise ValueError("max_engine_moves must be a positive integer")
        engine_moves = 0

        if self.state is GamePhase.InitAndCalibrate:
            if self.game_state.is_game_over():
                self._transition(GamePhase.GameOver, "already_game_over", self.game_state.result())
            elif self.game_state.turn() == self.robot_color:
                self._transition(GamePhase.EngineThink, "initialized_robot_to_move")
            else:
                self._transition(GamePhase.WaitHumanMove, "initialized_human_to_move")

        while self.state not in (GamePhase.GameOver, GamePhase.HumanHelp):
            if self._quit_requested:
                break
            if self.state is GamePhase.EngineThink:
                if not self._execute_robot_move():
                    break
                engine_moves += 1
                if self.game_state.is_game_over():
                    self._transition(GamePhase.GameOver, "engine_ended_game", self.game_state.result())
                    break
                self.sleep_fn(self.cooldown_s)
                self._transition(GamePhase.WaitHumanMove, "engine_move_complete")
                if max_engine_moves is not None and engine_moves >= max_engine_moves:
                    break
                continue

            if self.state is not GamePhase.WaitHumanMove:
                break
            try:
                human_move = self._human_move(turn_trigger, input_fn)
            except Exception as exc:
                self._transition(GamePhase.HumanHelp, "human_input_failed", str(exc))
                output_fn(str(exc))
                break
            if human_move is None or not human_move:
                if turn_trigger == "vision":
                    self.sleep_fn(vision_poll_interval_s)
                    continue
                continue
            lowered = human_move.lower()
            if lowered == "quit":
                self._quit_requested = True
                self._transition(GamePhase.HumanHelp, "user_quit")
                break
            if lowered == "estop":
                try:
                    self.robot.emergency_stop()
                    output_fn("Emergency stop latched; request operator assistance.")
                except Exception as exc:
                    output_fn(f"Emergency stop failed: {exc}")
                self._transition(GamePhase.HumanHelp, "emergency_stop_requested")
                break
            if self._process_human_move(human_move, output_fn):
                if self.state is GamePhase.GameOver:
                    break
        return self.game_state

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            self.engine.close()
        finally:
            self.robot.close()


__all__ = [
    "GameLoop",
    "VisionMoveCallback",
    "VerificationCallback",
    "StabilityCallback",
    "RecoveryCallback",
]

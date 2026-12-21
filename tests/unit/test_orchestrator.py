from dataclasses import replace
from pathlib import Path

import pytest

from src.chess_engine.engine import FakeEngine
from src.chess_engine.game_state import GameState
from src.core.config import load_calibration, load_config
from src.core.errors import IllegalMoveError
from src.core.types import BoardState, Color
from src.hardware.mock_robot import MockRobot
from src.orchestrator.cli import build_parser, main
from src.orchestrator.game_loop import GameLoop
from src.orchestrator.state_machine import (
    GamePhase,
    GameStateMachine,
    InvalidTransitionError,
)

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def setup_robot_black():
    cfg = replace(load_config(ROOT / "config/default.yaml"), robot_plays_white=False)
    calibration = load_calibration(ROOT / "config/hand_eye_calibration.yaml")
    robot = MockRobot(config=cfg)
    return cfg, calibration, robot


def test_fsm_validates_and_logs_transitions():
    machine = GameStateMachine()
    event = machine.transition(GamePhase.WaitHumanMove, "initialized")
    assert event.previous is GamePhase.InitAndCalibrate
    assert event.current is GamePhase.WaitHumanMove
    assert machine.state is GamePhase.WaitHumanMove
    assert machine.events == [event]
    with pytest.raises(InvalidTransitionError):
        machine.transition(GamePhase.PlanAndExecute, "skip validation")
    with pytest.raises(InvalidTransitionError):
        machine.transition("NotAState", "bad state")


def test_cli_human_turn_engine_reply_verify_and_cooldown(setup_robot_black):
    cfg, calibration, robot = setup_robot_black
    engine = FakeEngine(["e7e5"])
    verified = []
    sleeps = []

    loop = GameLoop(
        robot, engine, cfg, calibration,
        game_state=GameState(),
        robot_color=Color.BLACK,
        verification_callback=lambda expected: verified.append(expected) or True,
        stability_callback=lambda: True,
        cooldown_s=0.4,
        sleep_fn=sleeps.append,
    )
    inputs = iter(["e2e4"])
    loop.run(input_fn=lambda _: next(inputs), max_engine_moves=1)

    assert loop.game_state.board.peek().uci() == "e7e5"
    assert loop.game_state.board.move_stack[-2].uci() == "e2e4"
    assert len(verified) == 1
    assert verified[0].occupancy["e5"].value == "black"
    assert sleeps == [0.4]
    assert loop.state is GamePhase.WaitHumanMove
    assert [event.current for event in loop.event_log].count(GamePhase.VerifyBoard) == 1
    loop.close()


def test_vision_trigger_accepts_detected_uci(setup_robot_black):
    cfg, calibration, robot = setup_robot_black
    loop = GameLoop(
        robot,
        FakeEngine(["e7e5"]),
        cfg,
        calibration,
        robot_color=Color.BLACK,
        vision_move_callback=lambda state: "e2e4",
        cooldown_s=0,
        sleep_fn=lambda _: None,
    )
    loop.run(turn_trigger="vision", max_engine_moves=1)
    assert loop.game_state.board.move_stack[-2].uci() == "e2e4"
    assert loop.game_state.board.peek().uci() == "e7e5"
    loop.close()


def test_invalid_cli_move_is_rejected_without_advancing_position(setup_robot_black):
    cfg, calibration, robot = setup_robot_black
    messages = []
    inputs = iter(["e2e5", "e2e4"])
    loop = GameLoop(robot, FakeEngine(["e7e5"]), cfg, calibration,
                    robot_color=Color.BLACK, cooldown_s=0, sleep_fn=lambda _: None)
    loop.run(input_fn=lambda _: next(inputs), output_fn=messages.append, max_engine_moves=1)
    assert messages and messages[0].startswith("Illegal move:")
    assert loop.game_state.board.move_stack[0].uci() == "e2e4"
    loop.close()


def test_verification_failure_retries_once_then_succeeds(setup_robot_black):
    cfg, calibration, robot = setup_robot_black
    results = iter([False, True])
    recovery_attempts = []
    loop = GameLoop(
        robot, FakeEngine(["e7e5"]), cfg, calibration,
        robot_color=Color.BLACK,
        verification_callback=lambda expected: next(results),
        recovery_callback=lambda error, attempt: recovery_attempts.append(attempt) or True,
        cooldown_s=0,
        sleep_fn=lambda _: None,
    )
    loop.run(input_fn=lambda _: "e2e4", max_engine_moves=1)
    assert recovery_attempts == [1]
    # Each execution includes an observation-pose command; the retry repeats it.
    assert sum(getattr(command, "pose_name", None) == "observe" for command in robot.command_log) == 2
    assert loop.game_state.board.peek().uci() == "e7e5"
    loop.close()


def test_failed_recovery_escalates_to_human_help(setup_robot_black):
    cfg, calibration, robot = setup_robot_black
    loop = GameLoop(
        robot, FakeEngine(["e7e5"]), cfg, calibration,
        robot_color=Color.BLACK,
        verification_callback=lambda expected: False,
        recovery_callback=lambda error, attempt: False,
        cooldown_s=0,
        sleep_fn=lambda _: None,
    )
    loop.run(input_fn=lambda _: "e2e4", max_engine_moves=1)
    assert loop.state is GamePhase.HumanHelp
    assert loop.game_state.board.peek().uci() == "e2e4"
    assert loop.event_log[-1].current is GamePhase.HumanHelp
    loop.close()


def test_execution_failure_retries_only_with_recovery_policy(setup_robot_black, monkeypatch):
    cfg, calibration, robot = setup_robot_black
    original_execute = robot.execute
    attempts = {"count": 0}

    def flaky_execute(command):
        attempts["count"] += 1
        if attempts["count"] == 1:
            raise RuntimeError("transient mock fault")
        original_execute(command)

    monkeypatch.setattr(robot, "execute", flaky_execute)
    recoveries = []
    loop = GameLoop(
        robot, FakeEngine(["e7e5"]), cfg, calibration,
        robot_color=Color.BLACK,
        recovery_callback=lambda error, attempt: recoveries.append(attempt) or True,
        cooldown_s=0,
        sleep_fn=lambda _: None,
    )
    loop.run(input_fn=lambda _: "e2e4", max_engine_moves=1)
    assert recoveries == [1]
    assert loop.game_state.board.peek().uci() == "e7e5"
    loop.close()


def test_estop_and_quit_cli_commands(setup_robot_black):
    cfg, calibration, robot = setup_robot_black
    loop = GameLoop(robot, FakeEngine(), cfg, calibration, robot_color=Color.BLACK)
    loop.run(input_fn=lambda _: "estop")
    assert robot.emergency_stopped is True
    assert loop.state is GamePhase.HumanHelp
    loop.close()

    _, _, robot2 = setup_robot_black
    loop2 = GameLoop(robot2, FakeEngine(), cfg, calibration, robot_color=Color.BLACK)
    loop2.run(input_fn=lambda _: "quit")
    assert loop2.state is GamePhase.HumanHelp
    loop2.close()


def test_robot_white_gets_first_engine_move(setup_robot_black):
    cfg, calibration, robot = setup_robot_black
    cfg = replace(cfg, robot_plays_white=True)
    robot = MockRobot(config=cfg)
    loop = GameLoop(robot, FakeEngine(["e2e4"]), cfg, calibration,
                    robot_color=Color.WHITE, cooldown_s=0, sleep_fn=lambda _: None)
    loop.run(max_engine_moves=1)
    assert loop.game_state.board.peek().uci() == "e2e4"
    assert loop.state is GamePhase.WaitHumanMove
    loop.close()


def test_cli_options_and_phase_two_robot_exit(capsys):
    args = build_parser().parse_args([
        "--mock", "--engine", "fake", "--color", "black", "--turn-trigger", "vision"
    ])
    assert args.mock is True
    assert args.engine == "fake"
    assert args.color == "black"
    assert args.turn_trigger == "vision"
    assert main(["--robot"]) == 0
    assert "Phase 2" in capsys.readouterr().out

"""Command-line entry point for the mock chess robot game."""

from __future__ import annotations

import argparse
from dataclasses import replace
from pathlib import Path

from src.core.config import load_calibration, load_config
from src.core.types import Color
from src.chess_engine.engine import FakeEngine, StockfishEngine
from src.chess_engine.game_state import GameState
from src.hardware.mock_robot import MockRobot
from .game_loop import GameLoop
from .state_machine import GamePhase


_REPO_ROOT = Path(__file__).resolve().parents[2]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Play a physical chess game with ChessMate")
    runtime = parser.add_mutually_exclusive_group()
    runtime.add_argument("--mock", dest="mock", action="store_true", help="Use the offline mock robot (default)")
    runtime.add_argument("--robot", dest="mock", action="store_false", help="Use physical robot (Phase 2, not implemented)")
    parser.set_defaults(mock=True)
    parser.add_argument("--engine", choices=("fake", "stockfish"), default="fake")
    parser.add_argument("--color", choices=("white", "black"), default="white",
                        help="Color played by the robot")
    parser.add_argument("--turn-trigger", choices=("cli", "vision"), default="cli")
    parser.add_argument("--config", type=Path, default=_REPO_ROOT / "config/default.yaml")
    parser.add_argument("--calibration", type=Path,
                        default=_REPO_ROOT / "config/hand_eye_calibration.yaml")
    parser.add_argument("--engine-time-limit", type=float, default=1.0)
    parser.add_argument("--cooldown", type=float, default=0.25)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if not args.mock:
        print("Physical robot support is Phase 2 and is not implemented; exiting without connecting.")
        return 0

    try:
        config = load_config(args.config)
        config = replace(config, robot_plays_white=(args.color == "white"))
        calibration = load_calibration(args.calibration)
    except Exception as exc:
        parser.exit(2, f"Configuration error: {exc}\n")

    engine = FakeEngine() if args.engine == "fake" else StockfishEngine()
    robot = MockRobot(config=config)
    loop = GameLoop(
        robot,
        engine,
        config,
        calibration,
        game_state=GameState(),
        robot_color=Color.WHITE if args.color == "white" else Color.BLACK,
        engine_time_limit_s=args.engine_time_limit,
        cooldown_s=args.cooldown,
    )
    try:
        loop.run(turn_trigger=args.turn_trigger)
        if loop.quit_requested:
            return 0
        if loop.state is GamePhase.HumanHelp:
            if args.turn_trigger == "vision":
                return 2
            return 1
        return 0
    except KeyboardInterrupt:
        try:
            robot.emergency_stop()
        finally:
            print("Interrupted; emergency stop requested.")
        return 130
    finally:
        loop.close()


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = ["build_parser", "main"]

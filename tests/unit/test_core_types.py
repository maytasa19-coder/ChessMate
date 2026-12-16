from dataclasses import FrozenInstanceError
import pytest
from src.core.types import (Color, StandingZone, Pose3D, Pose2D, BoardState,
                            ChessMove, MoveArm, SetGripper, MoveArmNamed,
                            DriveVelocity, NavigateToZone, AlignToZone,
                            StopChassis, Wait, RobotCommand)
from src.core import errors

def test_frozen_pose():
    pose = Pose3D(0, 0.1, 0.2)
    with pytest.raises(FrozenInstanceError):
        pose.x = 1

def test_independent_confidence_defaults():
    a, b = BoardState({}), BoardState({})
    a.confidence["a1"] = 1
    assert b.confidence == {}

def test_chess_move_contract():
    move = ChessMove("e5d6", "e5", "d6", "P", Color.WHITE, True,
                     "d5", "P", False, None, True, None)
    assert move.captured_square != move.to_square

def test_command_union():
    commands = [MoveArm(Pose3D(0, .1, .2), -90, 1), SetGripper(True),
                MoveArmNamed("carry"), DriveVelocity(10, 90, 0, 1),
                NavigateToZone(StandingZone.FAR_SIDE, (Pose2D(0, 1, 0),)),
                AlignToZone(StandingZone.FAR_SIDE, 3, .005, 2),
                StopChassis(), Wait(1)]
    assert all(isinstance(c, RobotCommand) for c in commands)

@pytest.mark.parametrize("name", ["ConfigError", "CalibrationError", "VisionError",
    "AlignmentErrorFailed", "IllegalMoveError", "UnreachableError",
    "NavigationError", "HardwareError"])
def test_domain_errors(name):
    assert issubclass(getattr(errors, name), errors.ChessRobotError)

import pytest

from src.core.config import load_config
from src.core.errors import HardwareError, NavigationError, UnreachableError
from src.core.types import (
    AlignToZone,
    DriveVelocity,
    MoveArm,
    MoveArmNamed,
    NavigateToZone,
    Pose2D,
    Pose3D,
    SetGripper,
    StandingZone,
    StopChassis,
    Wait,
)
from src.hardware import BaseRobot, MockRobot


@pytest.fixture
def config():
    return load_config("config/default.yaml")


def test_robot_dispatch_updates_state_log_and_virtual_clock(config):
    robot = MockRobot(config=config)
    robot.execute(MoveArm(Pose3D(0.1, 0.1, 0.3), -90, 0.5))
    robot.dispatch(SetGripper(False, 20))
    robot.execute(Wait(0.25))
    robot.execute(DriveVelocity(0.2, 0, 0, 0.5))

    assert robot.arm_pose == Pose3D(0.1, 0.1, 0.3)
    assert robot.gripper_open is False
    assert robot.gripper_width_value == 20
    assert robot.chassis_pose.x == pytest.approx(-0.9)
    assert robot.virtual_time_s == pytest.approx(1.25)
    assert len(robot.command_log) == 4


def test_named_arm_pose_and_remaining_dispatch_types(config):
    robot = MockRobot(config=config)
    robot.execute(MoveArmNamed("observe"))
    robot.execute(NavigateToZone(StandingZone.FAR_SIDE, (Pose2D(-1.0, 0.5, 0),)))
    robot.execute(AlignToZone(StandingZone.FAR_SIDE, 3, 0.005, 2))
    robot.execute(StopChassis())

    assert robot.arm_pose == Pose3D(0.0, 0.0, 0.35)
    assert robot.current_zone is StandingZone.FAR_SIDE
    assert isinstance(robot.command_log[-1], StopChassis)


def test_arm_workspace_bounds_raise_unreachable_error(config):
    robot = MockRobot(config=config)
    with pytest.raises(UnreachableError):
        robot.execute(MoveArm(Pose3D(0.6, 0.0, 0.2), 0, 1))
    assert robot.command_log == []
    assert robot.arm_pose == Pose3D(0.0, 0.0, 0.2)


def test_chassis_path_collision_raises_navigation_error(config):
    robot = MockRobot(config=config)
    with pytest.raises(NavigationError, match="intersects"):
        robot.execute(DriveVelocity(0.5, 0, 0, 2))
    assert robot.chassis_pose == Pose2D(-1.0, 0.0, 0.0)
    assert robot.command_log == []
    with pytest.raises(NavigationError, match="intersects"):
        robot.execute(NavigateToZone(StandingZone.FAR_SIDE, (Pose2D(1.0, 0.0, 0.0),)))


def test_chassis_bounds_raise_navigation_error(config):
    robot = MockRobot(
        config=config,
        chassis_bounds=(-1.1, -0.8, -1.0, 1.0),
        initial_chassis_pose=Pose2D(-1.0, 0.0, 0.0),
    )
    with pytest.raises(NavigationError, match="outside mock bounds"):
        robot.execute(DriveVelocity(0.5, 0, 0, 1))
    assert robot.command_log == []


def test_emergency_stop_latches_until_explicit_reset(config):
    robot = MockRobot(config=config)
    robot.emergency_stop()
    assert robot.emergency_stopped is True
    assert isinstance(robot.command_log[-1], StopChassis)
    with pytest.raises(HardwareError, match="emergency-stopped"):
        robot.execute(Wait(1))

    robot.reset_emergency_stop()
    robot.execute(Wait(1))
    assert robot.virtual_time_s == pytest.approx(1)


def test_invalid_command_values_do_not_advance_clock_or_log(config):
    robot = MockRobot(config=config)
    with pytest.raises(HardwareError, match="cannot be negative"):
        robot.execute(Wait(-1))
    with pytest.raises(HardwareError, match="non-negative integer"):
        robot.execute(SetGripper(True, -1))
    assert robot.virtual_time_s == 0
    assert robot.command_log == []


def test_close_disables_future_commands(config):
    robot = MockRobot(config=config)
    robot.close()
    robot.close()
    with pytest.raises(HardwareError, match="closed"):
        robot.execute(StopChassis())


def test_base_robot_is_abstract():
    with pytest.raises(TypeError):
        BaseRobot()

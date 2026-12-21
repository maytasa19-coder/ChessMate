"""Deterministic, hardware-free robot simulator with conservative safety checks."""

from __future__ import annotations

import math
from typing import TypeAlias

from src.core.config import AppConfig
from src.core.errors import HardwareError, NavigationError, UnreachableError
from src.core.geometry import segment_intersects_board
from src.core.types import (
    AlignToZone,
    DriveVelocity,
    MoveArm,
    MoveArmNamed,
    NavigateToZone,
    Pose2D,
    Pose3D,
    RobotCommand,
    SetGripper,
    StandingZone,
    StopChassis,
    Wait,
)
from .base_robot import BaseRobot

Bounds3D: TypeAlias = tuple[Pose3D, Pose3D]
Bounds2D: TypeAlias = tuple[float, float, float, float]

_DEFAULT_CONFIG = AppConfig(
    square_size_m=0.04,
    board_margin_m=0.10,
    robot_plays_white=True,
    zone_rank_boundary=4,
    observation_zone=StandingZone.NEAR_SIDE,
    transit_side="right",
)
_DEFAULT_ARM_BOUNDS = (Pose3D(-0.5, -0.5, 0.0), Pose3D(0.5, 0.5, 0.6))
_DEFAULT_CHASSIS_BOUNDS = (-1.5, 1.5, -1.5, 1.5)
_NAMED_POSES = {
    "home": Pose3D(0.0, 0.0, 0.20),
    "observe": Pose3D(0.0, 0.0, 0.35),
    "carry": Pose3D(0.0, 0.0, 0.25),
}


def _finite(values: tuple[float, ...], label: str) -> None:
    if not all(isinstance(value, (int, float)) and not isinstance(value, bool)
               and math.isfinite(value) for value in values):
        raise HardwareError(f"{label} values must be finite numbers")


class MockRobot(BaseRobot):
    """Simulate arm and chassis commands without importing hardware libraries.

    Chassis positions use the board-centered frame expected by
    :func:`segment_intersects_board`. Bounds can be overridden for a test or a
    specific offline setup; defaults are mock-only and are not physical limits.
    """

    def __init__(
        self,
        config: AppConfig | None = None,
        arm_bounds: Bounds3D = _DEFAULT_ARM_BOUNDS,
        arm_pitch_bounds: tuple[float, float] = (-180.0, 180.0),
        chassis_bounds: Bounds2D = _DEFAULT_CHASSIS_BOUNDS,
        initial_arm_pose: Pose3D = _NAMED_POSES["home"],
        initial_chassis_pose: Pose2D = Pose2D(-1.0, 0.0, 0.0),
        max_chassis_speed: float = 0.5,
        max_yaw_rate_deg_s: float = 180.0,
    ) -> None:
        self.config = config if config is not None else _DEFAULT_CONFIG
        self.arm_bounds = self._validate_arm_bounds(arm_bounds)
        self.arm_pitch_bounds = self._validate_pitch_bounds(arm_pitch_bounds)
        self.chassis_bounds = self._validate_chassis_bounds(chassis_bounds)
        _finite((max_chassis_speed, max_yaw_rate_deg_s), "Motion limit")
        if max_chassis_speed <= 0 or max_yaw_rate_deg_s <= 0:
            raise ValueError("Chassis speed and yaw-rate limits must be positive")
        self.max_chassis_speed = float(max_chassis_speed)
        self.max_yaw_rate_deg_s = float(max_yaw_rate_deg_s)

        self.arm_pose = initial_arm_pose
        self.arm_pitch_deg = 0.0
        self.chassis_pose = initial_chassis_pose
        self.gripper_open = True
        self.gripper_width_value: int | None = None
        self.current_zone: StandingZone | None = None
        self.clock_s = 0.0
        self.command_log: list[RobotCommand] = []
        self.emergency_stopped = False
        self._closed = False

        self._check_arm_pose(initial_arm_pose)
        self._check_chassis_pose(initial_chassis_pose)

    @staticmethod
    def _validate_arm_bounds(bounds: Bounds3D) -> Bounds3D:
        if (not isinstance(bounds, tuple) or len(bounds) != 2
                or not all(isinstance(pose, Pose3D) for pose in bounds)):
            raise ValueError("arm_bounds must be a pair of Pose3D values")
        low, high = bounds
        _finite((low.x, low.y, low.z, high.x, high.y, high.z), "Arm bound")
        if low.x >= high.x or low.y >= high.y or low.z >= high.z:
            raise ValueError("Each lower arm bound must be below its upper bound")
        return bounds

    @staticmethod
    def _validate_chassis_bounds(bounds: Bounds2D) -> Bounds2D:
        if not isinstance(bounds, tuple) or len(bounds) != 4:
            raise ValueError("chassis_bounds must be (min_x, max_x, min_y, max_y)")
        _finite(bounds, "Chassis bound")
        min_x, max_x, min_y, max_y = bounds
        if min_x >= max_x or min_y >= max_y:
            raise ValueError("Each lower chassis bound must be below its upper bound")
        return tuple(float(value) for value in bounds)  # type: ignore[return-value]

    @staticmethod
    def _validate_pitch_bounds(bounds: tuple[float, float]) -> tuple[float, float]:
        if not isinstance(bounds, tuple) or len(bounds) != 2:
            raise ValueError("arm_pitch_bounds must be (minimum, maximum)")
        _finite(bounds, "Arm pitch bound")
        if bounds[0] >= bounds[1]:
            raise ValueError("Minimum arm pitch must be below its maximum")
        return float(bounds[0]), float(bounds[1])

    @property
    def virtual_time_s(self) -> float:
        """Current simulated time in seconds."""
        return self.clock_s

    def _ensure_operational(self, command: RobotCommand | None = None) -> None:
        if self._closed:
            raise HardwareError("Robot is closed")
        if self.emergency_stopped and not isinstance(command, StopChassis):
            raise HardwareError("Robot is emergency-stopped; reset before issuing commands")

    def execute(self, command: RobotCommand) -> None:
        self._ensure_operational(command)
        super().execute(command)

    def _record(self, command: RobotCommand, duration_s: float = 0.0) -> None:
        _finite((duration_s,), "Command duration")
        if duration_s < 0:
            raise HardwareError("Command duration cannot be negative")
        self.command_log.append(command)
        self.clock_s += float(duration_s)

    def _check_arm_pose(self, pose: Pose3D) -> None:
        if not isinstance(pose, Pose3D):
            raise HardwareError("Arm target must be a Pose3D")
        _finite((pose.x, pose.y, pose.z), "Arm pose")
        low, high = self.arm_bounds
        if not (low.x <= pose.x <= high.x and low.y <= pose.y <= high.y
                and low.z <= pose.z <= high.z):
            raise UnreachableError(f"Arm pose outside mock workspace: {pose}")

    def _check_chassis_pose(self, pose: Pose2D) -> None:
        if not isinstance(pose, Pose2D):
            raise HardwareError("Chassis target must be a Pose2D")
        _finite((pose.x, pose.y, pose.yaw_deg), "Chassis pose")
        min_x, max_x, min_y, max_y = self.chassis_bounds
        if not (min_x <= pose.x <= max_x and min_y <= pose.y <= max_y):
            raise NavigationError(f"Chassis pose outside mock bounds: {pose}")

    def _check_chassis_path(self, start: Pose2D, end: Pose2D) -> None:
        self._check_chassis_pose(end)
        if segment_intersects_board(start, end, self.config):
            raise NavigationError("Chassis path intersects the padded chessboard")

    def move_arm(self, command: MoveArm) -> None:
        self._ensure_operational(command)
        _finite((command.pitch_deg, command.duration_s), "Arm command")
        if command.duration_s < 0:
            raise HardwareError("Command duration cannot be negative")
        self._check_arm_pose(command.pose)
        min_pitch, max_pitch = self.arm_pitch_bounds
        if not min_pitch <= command.pitch_deg <= max_pitch:
            raise UnreachableError("Arm pitch is outside mock limits")
        self.arm_pose = command.pose
        self.arm_pitch_deg = float(command.pitch_deg)
        self._record(command, command.duration_s)

    def set_gripper(self, command: SetGripper) -> None:
        self._ensure_operational(command)
        if not isinstance(command.open, bool):
            raise HardwareError("Gripper open state must be boolean")
        if command.width_value is not None and (type(command.width_value) is not int
                                                or command.width_value < 0):
            raise HardwareError("Gripper width_value must be a non-negative integer")
        self.gripper_open = command.open
        self.gripper_width_value = command.width_value
        self._record(command)

    def move_arm_named(self, command: MoveArmNamed) -> None:
        self._ensure_operational(command)
        try:
            pose = _NAMED_POSES[command.pose_name]
        except KeyError as exc:
            raise HardwareError(f"Unknown named arm pose: {command.pose_name!r}") from exc
        self._check_arm_pose(pose)
        self.arm_pose = pose
        self._record(command)

    def drive_velocity(self, command: DriveVelocity) -> None:
        self._ensure_operational(command)
        _finite((command.speed, command.direction_deg, command.yaw_rate, command.duration_s),
                "Drive command")
        if command.speed < 0 or command.duration_s < 0:
            raise HardwareError("Speed and duration cannot be negative")
        if command.speed > self.max_chassis_speed:
            raise NavigationError("Requested chassis speed exceeds mock limit")
        if abs(command.yaw_rate) > self.max_yaw_rate_deg_s:
            raise NavigationError("Requested yaw rate exceeds mock limit")
        angle = math.radians(command.direction_deg)
        end = Pose2D(
            self.chassis_pose.x + math.cos(angle) * command.speed * command.duration_s,
            self.chassis_pose.y + math.sin(angle) * command.speed * command.duration_s,
            self.chassis_pose.yaw_deg + command.yaw_rate * command.duration_s,
        )
        self._check_chassis_path(self.chassis_pose, end)
        self.chassis_pose = end
        self._record(command, command.duration_s)

    def navigate_to_zone(self, command: NavigateToZone) -> None:
        self._ensure_operational(command)
        if not isinstance(command.target_zone, StandingZone):
            raise NavigationError("Unknown target standing zone")
        current = self.chassis_pose
        for waypoint in command.waypoints:
            self._check_chassis_path(current, waypoint)
            current = waypoint
        self.chassis_pose = current
        self.current_zone = command.target_zone
        self._record(command)

    def align_to_zone(self, command: AlignToZone) -> None:
        self._ensure_operational(command)
        if not isinstance(command.zone, StandingZone):
            raise NavigationError("Unknown standing zone")
        if type(command.max_attempts) is not int or command.max_attempts < 1:
            raise NavigationError("max_attempts must be a positive integer")
        _finite((command.tol_xy_m, command.tol_yaw_deg), "Alignment tolerance")
        if command.tol_xy_m <= 0 or command.tol_yaw_deg <= 0:
            raise NavigationError("Alignment tolerances must be positive")
        self.current_zone = command.zone
        self._record(command)

    def stop_chassis(self, command: StopChassis) -> None:
        self._ensure_operational(command)
        self._record(command)

    def wait(self, command: Wait) -> None:
        self._ensure_operational(command)
        _finite((command.seconds,), "Wait duration")
        if command.seconds < 0:
            raise HardwareError("Wait duration cannot be negative")
        self._record(command, command.seconds)

    def emergency_stop(self) -> None:
        if self._closed:
            raise HardwareError("Robot is closed")
        self.emergency_stopped = True
        self._record(StopChassis())

    def reset_emergency_stop(self) -> None:
        """Explicitly clear the simulated emergency-stop latch."""
        if self._closed:
            raise HardwareError("Robot is closed")
        self.emergency_stopped = False

    def close(self) -> None:
        if self._closed:
            return
        self.emergency_stopped = True
        self._closed = True


__all__ = ["MockRobot"]

"""Hardware-independent robot interface and command dispatcher."""

from __future__ import annotations

from abc import ABC, abstractmethod

from src.core.errors import HardwareError
from src.core.types import (
    AlignToZone,
    DriveVelocity,
    MoveArm,
    MoveArmNamed,
    NavigateToZone,
    RobotCommand,
    SetGripper,
    StopChassis,
    Wait,
)


class BaseRobot(ABC):
    """Abstract robot API that dispatches the shared ``RobotCommand`` types."""

    def execute(self, command: RobotCommand) -> None:
        """Dispatch one typed command to its hardware-specific handler."""
        if isinstance(command, MoveArm):
            self.move_arm(command)
        elif isinstance(command, SetGripper):
            self.set_gripper(command)
        elif isinstance(command, MoveArmNamed):
            self.move_arm_named(command)
        elif isinstance(command, DriveVelocity):
            self.drive_velocity(command)
        elif isinstance(command, NavigateToZone):
            self.navigate_to_zone(command)
        elif isinstance(command, AlignToZone):
            self.align_to_zone(command)
        elif isinstance(command, StopChassis):
            self.stop_chassis(command)
        elif isinstance(command, Wait):
            self.wait(command)
        else:
            raise HardwareError(f"Unsupported robot command: {command!r}")

    def dispatch(self, command: RobotCommand) -> None:
        """Alias for :meth:`execute` for callers that prefer dispatcher naming."""
        self.execute(command)

    def dispatch_command(self, command: RobotCommand) -> None:
        """Explicitly named alias for :meth:`execute`."""
        self.execute(command)

    @abstractmethod
    def move_arm(self, command: MoveArm) -> None:
        """Move the arm to an absolute pose."""

    @abstractmethod
    def set_gripper(self, command: SetGripper) -> None:
        """Set the gripper state."""

    @abstractmethod
    def move_arm_named(self, command: MoveArmNamed) -> None:
        """Move the arm to a named safe pose."""

    @abstractmethod
    def drive_velocity(self, command: DriveVelocity) -> None:
        """Apply chassis velocity for the command duration."""

    @abstractmethod
    def navigate_to_zone(self, command: NavigateToZone) -> None:
        """Follow waypoints to a standing zone."""

    @abstractmethod
    def align_to_zone(self, command: AlignToZone) -> None:
        """Align the chassis to a standing zone."""

    @abstractmethod
    def stop_chassis(self, command: StopChassis) -> None:
        """Stop chassis motion."""

    @abstractmethod
    def wait(self, command: Wait) -> None:
        """Wait for the requested duration."""

    @abstractmethod
    def emergency_stop(self) -> None:
        """Immediately stop movement and latch the emergency stop."""

    @abstractmethod
    def close(self) -> None:
        """Release hardware resources."""


__all__ = ["BaseRobot"]

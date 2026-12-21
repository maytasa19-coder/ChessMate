"""Atomic arm command sequences for picking, placing, and carrying pieces."""

from __future__ import annotations

import math
from collections.abc import Iterable

from src.core.errors import UnreachableError
from src.core.types import MoveArm, Pose3D, RobotCommand, SetGripper

CommandSequence = tuple[RobotCommand, ...]


def _check_pose(pose: Pose3D, z_travel: float) -> None:
    values = (pose.x, pose.y, pose.z, z_travel)
    if not all(isinstance(value, (int, float)) and not isinstance(value, bool)
               and math.isfinite(value) for value in values):
        raise UnreachableError("Pick/place poses and travel height must be finite")
    if z_travel < pose.z:
        raise UnreachableError("z_travel must be at or above the piece surface")


def _above(pose: Pose3D, z_travel: float) -> Pose3D:
    return Pose3D(pose.x, pose.y, z_travel)


def _move(pose: Pose3D, pitch_deg: float, duration_s: float) -> MoveArm:
    if not all(math.isfinite(value) for value in (pitch_deg, duration_s)) or duration_s <= 0:
        raise UnreachableError("Arm pitch and duration must be finite; duration must be positive")
    return MoveArm(pose, float(pitch_deg), float(duration_s))


def pick(
    source: Pose3D,
    z_travel: float,
    *,
    pitch_deg: float = -90.0,
    duration_s: float = 1.0,
) -> CommandSequence:
    """Approach, grasp, and lift one piece without lateral low-level motion."""
    _check_pose(source, z_travel)
    safe = _above(source, z_travel)
    return (
        _move(safe, pitch_deg, duration_s),
        _move(source, pitch_deg, duration_s),
        SetGripper(False),
        _move(safe, pitch_deg, duration_s),
    )


def place(
    target: Pose3D,
    z_travel: float,
    *,
    pitch_deg: float = -90.0,
    duration_s: float = 1.0,
) -> CommandSequence:
    """Approach from travel height, release, and retreat vertically."""
    _check_pose(target, z_travel)
    safe = _above(target, z_travel)
    return (
        _move(safe, pitch_deg, duration_s),
        _move(target, pitch_deg, duration_s),
        SetGripper(True),
        _move(safe, pitch_deg, duration_s),
    )


def carry(
    source: Pose3D,
    target: Pose3D,
    z_travel: float,
    *,
    transit_commands: Iterable[RobotCommand] = (),
    pitch_deg: float = -90.0,
    duration_s: float = 1.0,
) -> CommandSequence:
    """Pick at *source*, transit laterally only at travel height, and place.

    ``transit_commands`` are inserted while the arm holds the piece above the
    source at ``z_travel``; this is intended for chassis navigation/alignment
    during a cross-zone carry.
    """
    _check_pose(source, z_travel)
    _check_pose(target, z_travel)
    transit = tuple(transit_commands)
    if any(isinstance(command, MoveArm) and command.pose.z < z_travel for command in transit):
        raise UnreachableError("Transit arm motion must remain at or above z_travel")
    # The source lift is the last arm movement before transit; destination
    # approach begins at the same safe height, so lateral motion stays elevated.
    return (
        *pick(source, z_travel, pitch_deg=pitch_deg, duration_s=duration_s),
        *transit,
        *place(target, z_travel, pitch_deg=pitch_deg, duration_s=duration_s),
    )


Pick = pick
Place = place
Carry = carry

__all__ = ["CommandSequence", "pick", "place", "carry", "Pick", "Place", "Carry"]

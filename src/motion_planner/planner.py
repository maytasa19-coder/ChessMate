"""Top-level conversion from a chess move to safe robot commands."""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping

from src.core.config import AppConfig, CalibrationData
from src.core.errors import ConfigError, UnreachableError
from src.core.geometry import square_to_arm_pose
from src.core.types import (
    ChessMove,
    MoveArmNamed,
    NavigateToZone,
    Pose2D,
    Pose3D,
    RobotCommand,
    StandingZone,
)
from .navigation import alignment_step, plan_perimeter_waypoints
from .pick_place import carry
from .zones import (
    GraveyardSlots,
    PromotionQueenSlots,
    graveyard_slot,
    promotion_queen_slot,
    square_to_zone,
)

ArmBounds = tuple[Pose3D, Pose3D]
ReachabilityCheck = Callable[[Pose3D, StandingZone], bool]


def _default_zone_poses(cfg: AppConfig, clearance_m: float = 0.05) -> dict[StandingZone, Pose2D]:
    half = 4 * cfg.square_size_m + cfg.board_margin_m + clearance_m
    near_sign = -1 if cfg.robot_plays_white else 1
    return {
        StandingZone.NEAR_SIDE: Pose2D(0.0, near_sign * half, 90.0 if near_sign < 0 else -90.0),
        StandingZone.FAR_SIDE: Pose2D(0.0, -near_sign * half, -90.0 if near_sign < 0 else 90.0),
    }


def _validate_arm_bounds(bounds: ArmBounds | None) -> ArmBounds | None:
    if bounds is None:
        return None
    if not isinstance(bounds, tuple) or len(bounds) != 2 or not all(isinstance(p, Pose3D) for p in bounds):
        raise ConfigError("arm_bounds must be a pair of Pose3D values")
    low, high = bounds
    values = (low.x, low.y, low.z, high.x, high.y, high.z)
    if not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in values):
        raise ConfigError("arm_bounds must contain finite coordinates")
    if low.x >= high.x or low.y >= high.y or low.z >= high.z:
        raise ConfigError("arm_bounds lower coordinates must be below upper coordinates")
    return bounds


def _check_pose_reachability(
    pose: Pose3D,
    zone: StandingZone,
    bounds: ArmBounds | None,
    reachability_check: ReachabilityCheck | None,
) -> None:
    if not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
               for v in (pose.x, pose.y, pose.z)):
        raise UnreachableError(f"Non-finite arm pose for {zone.value}: {pose!r}")
    if bounds is not None:
        low, high = bounds
        if not (low.x <= pose.x <= high.x and low.y <= pose.y <= high.y
                and low.z <= pose.z <= high.z):
            raise UnreachableError(f"Arm pose outside configured workspace for {zone.value}: {pose}")
    if reachability_check is not None and not reachability_check(pose, zone):
        raise UnreachableError(f"Arm pose rejected by reachability check for {zone.value}: {pose}")


def plan_move(
    move: ChessMove,
    cfg: AppConfig,
    calibration: CalibrationData,
    *,
    current_zone: StandingZone | None = None,
    current_chassis_pose: Pose2D | None = None,
    zone_poses: Mapping[StandingZone, Pose2D] | None = None,
    graveyard_slots: GraveyardSlots | None = None,
    promotion_queen_slots: PromotionQueenSlots | None = None,
    graveyard_start_indices: Mapping[StandingZone, int] | None = None,
    overlap_preference: StandingZone | str | None = None,
    overlap_ranks: int = 0,
    z_pick_offset_m: float = 0.0,
    z_travel: float = 0.12,
    step_duration_s: float = 1.0,
    arm_bounds: ArmBounds | None = None,
    reachability_check: ReachabilityCheck | None = None,
) -> tuple[RobotCommand, ...]:
    """Plan one legal chess move into a pre-flight checked command sequence.

    Capture and promotion storage locations are intentionally supplied by the
    caller because this repository's current configuration defines no physical
    graveyard/spare-piece coordinates. ``arm_bounds`` and ``reachability_check``
    are optional physical workspace constraints; calibrated finite poses are
    still checked before a plan is returned.
    """
    if not isinstance(move, ChessMove):
        raise TypeError("move must be a ChessMove")
    if current_zone is None:
        current_zone = cfg.observation_zone
    if not isinstance(current_zone, StandingZone):
        raise ConfigError("current_zone must be a StandingZone")
    if (not all(isinstance(value, (int, float)) and not isinstance(value, bool)
                and math.isfinite(value) for value in (z_pick_offset_m, z_travel, step_duration_s))
            or z_pick_offset_m < 0 or step_duration_s <= 0):
        raise ConfigError("Pick offset/travel height must be finite and duration positive")
    bounds = _validate_arm_bounds(arm_bounds)

    locations = _default_zone_poses(cfg)
    if zone_poses:
        for zone, pose in zone_poses.items():
            if not isinstance(zone, StandingZone) or not isinstance(pose, Pose2D):
                raise ConfigError("zone_poses must map StandingZone values to Pose2D values")
            locations[zone] = pose
    chassis_pose = current_chassis_pose or locations[current_zone]
    if not isinstance(chassis_pose, Pose2D):
        raise ConfigError("current_chassis_pose must be a Pose2D")

    commands: list[RobotCommand] = []
    reachable: list[tuple[Pose3D, StandingZone]] = []
    next_graveyard_index = {zone: 0 for zone in StandingZone}
    if graveyard_start_indices:
        for zone, index in graveyard_start_indices.items():
            if not isinstance(zone, StandingZone) or type(index) is not int or index < 0:
                raise ConfigError("graveyard_start_indices must map zones to non-negative integers")
            next_graveyard_index[zone] = index

    def square_zone(square: str) -> StandingZone:
        return square_to_zone(square, cfg, overlap_preference, overlap_ranks=overlap_ranks)

    def navigate_to(zone: StandingZone) -> None:
        nonlocal current_zone, chassis_pose
        if current_zone == zone:
            return
        target = locations[zone]
        waypoints = plan_perimeter_waypoints(
            chassis_pose, target, cfg, transit_side=cfg.transit_side,
        )
        commands.append(NavigateToZone(zone, waypoints))
        commands.append(alignment_step(zone))
        current_zone = zone
        chassis_pose = target

    def board_pose(square: str, zone: StandingZone) -> Pose3D:
        pose = square_to_arm_pose(square, zone, z_pick_offset_m, calibration, cfg)
        reachable.extend(((pose, zone), (Pose3D(pose.x, pose.y, z_travel), zone)))
        return pose

    def graveyard_pose(zone: StandingZone) -> Pose3D:
        if graveyard_slots is None:
            raise ConfigError("graveyard_slots are required for captures or promoted pawns")
        index = next_graveyard_index[zone]
        pose = graveyard_slot(zone, index, graveyard_slots)
        next_graveyard_index[zone] = index + 1
        reachable.extend(((pose, zone), (Pose3D(pose.x, pose.y, z_travel), zone)))
        return pose

    def move_piece(source: Pose3D, source_zone: StandingZone,
                   target: Pose3D, target_zone: StandingZone) -> None:
        nonlocal current_zone, chassis_pose
        navigate_to(source_zone)
        transit: tuple[RobotCommand, ...] = ()
        if source_zone != target_zone:
            destination = locations[target_zone]
            route = plan_perimeter_waypoints(
                chassis_pose, destination, cfg, transit_side=cfg.transit_side,
            )
            transit = (NavigateToZone(target_zone, route), alignment_step(target_zone))
            current_zone = target_zone
            chassis_pose = destination
        commands.extend(carry(source, target, z_travel, transit_commands=transit,
                              duration_s=step_duration_s))

    def remove_captured_piece(square: str) -> None:
        zone = square_zone(square)
        source = board_pose(square, zone)
        storage = graveyard_pose(zone)
        move_piece(source, zone, storage, zone)

    # Remove the captured man first, including the off-destination en-passant pawn.
    if move.is_capture:
        if move.captured_square is None:
            raise ConfigError("Capturing move is missing captured_square")
        remove_captured_piece(move.captured_square)

    from_zone = square_zone(move.from_square)
    to_zone = square_zone(move.to_square)
    source_pose = board_pose(move.from_square, from_zone)
    destination_pose = board_pose(move.to_square, to_zone)

    if move.promotion is not None:
        pawn_storage = graveyard_pose(from_zone)
        move_piece(source_pose, from_zone, pawn_storage, from_zone)
        if promotion_queen_slots is None:
            raise ConfigError("promotion_queen_slots are required for promotion moves")
        spare_queen = promotion_queen_slot(to_zone, promotion_queen_slots)
        reachable.extend(((spare_queen, to_zone),
                          (Pose3D(spare_queen.x, spare_queen.y, z_travel), to_zone)))
        move_piece(spare_queen, to_zone, destination_pose, to_zone)
    else:
        move_piece(source_pose, from_zone, destination_pose, to_zone)

    if move.is_castling:
        if move.rook_move is None:
            raise ConfigError("Castling move is missing rook_move")
        rook_from, rook_to = move.rook_move
        rook_from_zone, rook_to_zone = square_zone(rook_from), square_zone(rook_to)
        move_piece(board_pose(rook_from, rook_from_zone), rook_from_zone,
                   board_pose(rook_to, rook_to_zone), rook_to_zone)

    # Leave the robot in its configured observation zone and named safe pose.
    navigate_to(cfg.observation_zone)
    commands.append(MoveArmNamed("observe"))

    # Pre-flight every calibrated contact and travel-height point before exposing
    # any commands to the caller. Named safe poses are hardware-defined contracts.
    for pose, zone in reachable:
        _check_pose_reachability(pose, zone, bounds, reachability_check)
    return tuple(commands)


__all__ = ["ArmBounds", "ReachabilityCheck", "plan_move"]

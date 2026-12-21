from dataclasses import replace
from pathlib import Path

import pytest

from src.chess_engine.game_state import GameState
from src.core.config import load_calibration, load_config
from src.core.errors import ConfigError, NavigationError, UnreachableError
from src.core.geometry import segment_intersects_board
from src.core.types import (
    ChessMove,
    Color,
    MoveArm,
    MoveArmNamed,
    NavigateToZone,
    Pose2D,
    Pose3D,
    SetGripper,
    StandingZone,
)
from src.motion_planner import (
    alignment_step,
    carry,
    graveyard_slot,
    pick,
    plan_move,
    plan_perimeter_waypoints,
    place,
    promotion_queen_slot,
    square_to_zone,
)

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def cfg():
    return load_config(ROOT / "config/default.yaml")


@pytest.fixture
def calibration():
    return load_calibration(ROOT / "config/hand_eye_calibration.yaml")


def test_square_to_zone_respects_robot_color_and_overlap_preference(cfg):
    assert square_to_zone("a1", cfg) is StandingZone.NEAR_SIDE
    assert square_to_zone("h8", cfg) is StandingZone.FAR_SIDE
    black_cfg = replace(cfg, robot_plays_white=False)
    assert square_to_zone("h8", black_cfg) is StandingZone.NEAR_SIDE
    assert square_to_zone("a1", black_cfg) is StandingZone.FAR_SIDE
    assert square_to_zone(
        "e4", cfg, overlap_ranks=1
    ) is StandingZone.NEAR_SIDE
    assert square_to_zone(
        "e4", cfg, StandingZone.FAR_SIDE, overlap_ranks=1
    ) is StandingZone.FAR_SIDE


def test_zone_slot_lookups_and_missing_config():
    near_slots = (Pose3D(-0.2, 0.4, 0), Pose3D(-0.25, 0.4, 0))
    graves = {StandingZone.NEAR_SIDE: near_slots}
    assert graveyard_slot(StandingZone.NEAR_SIDE, 1, graves) == near_slots[1]
    queens = {StandingZone.FAR_SIDE: Pose3D(0.2, 0.3, 0)}
    assert promotion_queen_slot(StandingZone.FAR_SIDE, queens) == queens[StandingZone.FAR_SIDE]
    with pytest.raises(ConfigError):
        graveyard_slot(StandingZone.FAR_SIDE, 0, graves)
    with pytest.raises(ConfigError):
        promotion_queen_slot(StandingZone.NEAR_SIDE, queens)


def test_perimeter_navigation_routes_around_exclusion_box(cfg):
    start = Pose2D(0, -0.5, 0)
    goal = Pose2D(0, 0.5, 180)
    waypoints = plan_perimeter_waypoints(start, goal, cfg, transit_side="right")
    assert waypoints[-1] == goal
    assert any(point.x > 0 for point in waypoints)
    previous = start
    for point in waypoints:
        assert not segment_intersects_board(previous, point, cfg)
        previous = point
    with pytest.raises(NavigationError):
        plan_perimeter_waypoints(Pose2D(0, 0, 0), goal, cfg)


def test_alignment_step_uses_shared_contract():
    command = alignment_step(StandingZone.FAR_SIDE, max_attempts=4)
    assert command.zone is StandingZone.FAR_SIDE
    assert command.max_attempts == 4


def test_pick_place_and_carry_are_atomic_and_travel_height_safe():
    source = Pose3D(-0.1, 0.1, 0)
    target = Pose3D(0.2, 0.3, 0)
    picked = pick(source, 0.12)
    placed = place(target, 0.12)
    commands = carry(source, target, 0.12)
    assert isinstance(picked[2], SetGripper) and picked[2].open is False
    assert isinstance(placed[2], SetGripper) and placed[2].open is True
    assert commands[0] == MoveArm(Pose3D(source.x, source.y, 0.12), -90, 1.0)
    # The source lift, any lateral move, and destination approach remain high.
    arm_moves = [command for command in commands if isinstance(command, MoveArm)]
    for previous, current in zip(arm_moves, arm_moves[1:]):
        if (previous.pose.x, previous.pose.y) != (current.pose.x, current.pose.y):
            assert previous.pose.z >= 0.12
            assert current.pose.z >= 0.12
    with pytest.raises(UnreachableError):
        carry(source, target, -0.1)
    with pytest.raises(UnreachableError):
        carry(source, target, 0.12, transit_commands=(MoveArm(Pose3D(0, 0, 0.05), -90, 1),))


def test_plan_simple_move_returns_observation_pose(cfg, calibration):
    state = GameState()
    move = state.to_chess_move("e2e4")
    commands = plan_move(move, cfg, calibration)
    assert commands[-1] == MoveArmNamed("observe")
    assert not any(isinstance(command, NavigateToZone) for command in commands)
    assert any(isinstance(command, MoveArm) for command in commands)


def test_plan_cross_zone_move_includes_collision_free_navigation(cfg, calibration):
    state = GameState("4k3/8/8/8/3P4/8/8/4K3 w - - 0 1")
    commands = plan_move(state.to_chess_move("d4d5"), cfg, calibration)
    routes = [command for command in commands if isinstance(command, NavigateToZone)]
    assert routes
    assert routes[0].target_zone is StandingZone.FAR_SIDE


def test_plan_capture_uses_captured_square_graveyard_slot(cfg, calibration):
    state = GameState("4k3/8/8/3p4/4P3/8/8/4K3 w - - 0 1")
    slots = {
        StandingZone.NEAR_SIDE: (Pose3D(-0.2, 0.45, 0),),
        StandingZone.FAR_SIDE: (Pose3D(0.2, 0.45, 0),),
    }
    commands = plan_move(state.to_chess_move("e4d5"), cfg, calibration, graveyard_slots=slots)
    assert commands[-1] == MoveArmNamed("observe")
    moves = [command for command in commands if isinstance(command, MoveArm)]
    assert any(command.pose == slots[StandingZone.FAR_SIDE][0] for command in moves)


def test_plan_en_passant_stores_pawn_from_captured_square(cfg, calibration):
    state = GameState("4k3/8/8/3pP3/8/8/8/4K3 w - d6 0 1")
    slots = {StandingZone.FAR_SIDE: (Pose3D(0.2, 0.45, 0),)}
    commands = plan_move(state.to_chess_move("e5d6"), cfg, calibration, graveyard_slots=slots)
    assert any(isinstance(command, MoveArm) and command.pose == slots[StandingZone.FAR_SIDE][0]
               for command in commands)


def test_plan_castling_moves_king_and_rook(cfg, calibration):
    state = GameState("r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1")
    commands = plan_move(state.to_chess_move("e1g1"), cfg, calibration)
    arm_targets = [command.pose for command in commands if isinstance(command, MoveArm)]
    rook_start = calibration.zones[StandingZone.NEAR_SIDE].tx + 7.5 * cfg.square_size_m
    rook_end = calibration.zones[StandingZone.NEAR_SIDE].tx + 5.5 * cfg.square_size_m
    assert any(pose.x == pytest.approx(rook_start) for pose in arm_targets)
    assert any(pose.x == pytest.approx(rook_end) for pose in arm_targets)


def test_plan_promotion_replaces_pawn_with_spare_queen(cfg, calibration):
    state = GameState("4k3/P7/8/8/8/8/8/4K3 w - - 0 1")
    graves = {StandingZone.FAR_SIDE: (Pose3D(0.2, 0.45, 0),)}
    queens = {StandingZone.FAR_SIDE: Pose3D(0.25, 0.45, 0)}
    commands = plan_move(
        state.to_chess_move("a7a8q"), cfg, calibration,
        graveyard_slots=graves, promotion_queen_slots=queens,
    )
    targets = [command.pose for command in commands if isinstance(command, MoveArm)]
    assert graves[StandingZone.FAR_SIDE][0] in targets
    assert queens[StandingZone.FAR_SIDE] in targets


def test_plan_requires_storage_and_preflights_arm_reachability(cfg, calibration):
    capture = GameState("4k3/8/8/3p4/4P3/8/8/4K3 w - - 0 1").to_chess_move("e4d5")
    with pytest.raises(ConfigError, match="graveyard_slots"):
        plan_move(capture, cfg, calibration)

    quiet = GameState().to_chess_move("e2e4")
    bounds = (Pose3D(-0.01, -0.01, 0), Pose3D(0.01, 0.01, 0.2))
    with pytest.raises(UnreachableError, match="outside configured workspace"):
        plan_move(quiet, cfg, calibration, arm_bounds=bounds)


def test_plan_checks_reachability_callback_before_returning(cfg, calibration):
    seen = []

    def reject_all(pose, zone):
        seen.append((pose, zone))
        return False

    with pytest.raises(UnreachableError, match="reachability check"):
        plan_move(GameState().to_chess_move("e2e4"), cfg, calibration,
                  reachability_check=reject_all)
    assert seen

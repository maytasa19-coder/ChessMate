from dataclasses import replace
from pathlib import Path
import numpy as np
import pytest
from src.core.config import load_config, load_calibration
from src.core.errors import CalibrationError
from src.core.geometry import (square_to_board, board_to_square, orient_board_point,
    pixel_to_board, board_to_pixel, square_to_arm_pose, arm_to_board,
    segment_intersects_board)
from src.core.types import StandingZone, Pose2D

ROOT = Path(__file__).resolve().parents[2]
@pytest.fixture
def cfg():
    return load_config(ROOT / "config/default.yaml")

@pytest.fixture
def calib():
    return load_calibration(ROOT / "config/hand_eye_calibration.yaml")

@pytest.mark.parametrize("zone", list(StandingZone))
@pytest.mark.parametrize("white", [True, False])
def test_all_squares_round_trip(cfg, calib, zone, white):
    cfg = replace(cfg, robot_plays_white=white)
    for file in "abcdefgh":
        for rank in "12345678":
            sq = file + rank
            pose = square_to_arm_pose(sq, zone, .02, calib, cfg)
            assert arm_to_board(pose, zone, calib) == pytest.approx(square_to_board(sq, cfg))
            assert board_to_square(*arm_to_board(pose, zone, calib), cfg) == sq

def test_orientation(cfg):
    point = square_to_board("a1", cfg)
    assert orient_board_point(*point, cfg) == point
    assert orient_board_point(*point, replace(cfg, robot_plays_white=False)) == pytest.approx(square_to_board("h8", cfg))

@pytest.mark.parametrize("square", ["a0", "i4", "a10", "", "A1"])
def test_invalid_square(cfg, square):
    with pytest.raises(ValueError):
        square_to_board(square, cfg)

def test_homography_round_trip():
    h = np.array([[.01, .002, .1], [0, .01, -.2], [.0001, 0, 1]])
    p = (30., 50.)
    assert board_to_pixel(pixel_to_board(p, h), h) == pytest.approx(p)

def test_singular_homography():
    with pytest.raises(CalibrationError):
        board_to_pixel((0, 0), np.zeros((3, 3)))

def test_perimeter(cfg):
    assert segment_intersects_board(Pose2D(-1, 0, 0), Pose2D(1, 0, 0), cfg)
    assert not segment_intersects_board(Pose2D(-1, 1, 0), Pose2D(1, 1, 0), cfg)
    edge = 4 * cfg.square_size_m + cfg.board_margin_m
    assert segment_intersects_board(Pose2D(-1, edge, 0), Pose2D(1, edge, 0), cfg)

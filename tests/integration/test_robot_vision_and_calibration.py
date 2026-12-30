"""Integration tests for robot vision & calibration scripts on real captures."""
from pathlib import Path

import cv2
import numpy as np
import pytest

from scripts.auto_calibrate_board import (
    compute_alignment_metrics,
    detect_outer_corners,
    order_corners,
)
from scripts.vision_pick_white_king import (
    crop_e1,
    detect_empty_homography,
    find_white_king_centroid,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
EMPTY_IMG_PATH = REPO_ROOT / "tests" / "test_images" / "empty.jpg"
POSITION_IMG_PATH = REPO_ROOT / "tests" / "test_images" / "position.jpg"


def test_order_corners_canonical_order():
    shuffled = np.array([[520, 30], [45, 350], [185, 20], [635, 370]], dtype=np.float32)
    ordered = order_corners(shuffled)
    assert ordered.shape == (4, 2)
    # top-left, top-right, bottom-right, bottom-left
    assert ordered[0][0] < ordered[1][0]
    assert ordered[0][1] < ordered[3][1]
    assert ordered[2][0] > ordered[3][0]
    assert ordered[2][1] > ordered[1][1]


@pytest.mark.skipif(not EMPTY_IMG_PATH.exists(), reason="empty.jpg capture not present")
def test_auto_calibrate_detects_real_empty_board():
    empty_img = cv2.imread(str(EMPTY_IMG_PATH))
    assert empty_img is not None
    corners = detect_outer_corners(empty_img)
    assert corners is not None
    assert corners.shape == (4, 2)

    metrics = compute_alignment_metrics(corners)
    assert metrics["top_y"] >= 15.0
    assert 200.0 <= metrics["center_x"] <= 440.0
    assert 250.0 <= metrics["bottom_y"] <= 430.0
    assert abs(metrics["tilt_deg"]) <= 5.0


@pytest.mark.skipif(
    not (EMPTY_IMG_PATH.exists() and POSITION_IMG_PATH.exists()),
    reason="empty.jpg and position.jpg captures required",
)
def test_e1_occupancy_delta_and_white_king_centroid():
    empty_img = cv2.imread(str(EMPTY_IMG_PATH))
    pos_img = cv2.imread(str(POSITION_IMG_PATH))
    assert empty_img is not None and pos_img is not None

    homography = detect_empty_homography(empty_img, 640)
    empty_e1 = crop_e1(empty_img, homography, 640)
    pos_e1 = crop_e1(pos_img, homography, 640)
    delta = float(np.mean(np.abs(pos_e1.astype(np.float32) - empty_e1.astype(np.float32))))
    assert delta > 40.0

    det = find_white_king_centroid(pos_img)
    assert det is not None
    cx, cy, area = det
    assert 300.0 <= cx <= 485.0
    assert 260.0 <= cy <= 465.0
    assert area >= 600.0

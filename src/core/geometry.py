"""Pure geometry; no hardware dependencies."""
import math
import numpy as np
from .config import AppConfig, CalibrationData
from .errors import CalibrationError
from .types import Pose2D, Pose3D, Square, StandingZone

def square_to_board(square: Square, cfg: AppConfig) -> tuple[float, float]:
    """Return square centre in the board frame rooted at a1."""
    if not isinstance(square, str) or len(square) != 2 or square[0] not in "abcdefgh" or square[1] not in "12345678":
        raise ValueError(f"Invalid square: {square!r}")
    return ((ord(square[0]) - ord("a") + 0.5) * cfg.square_size_m,
            (int(square[1]) - 0.5) * cfg.square_size_m)

def board_to_square(bx: float, by: float, cfg: AppConfig) -> Square:
    size = cfg.square_size_m
    if not (0 <= bx < 8 * size and 0 <= by < 8 * size):
        raise ValueError("Point lies outside board")
    return f"{chr(ord('a') + math.floor(bx / size))}{math.floor(by / size) + 1}"

def orient_board_point(bx: float, by: float, cfg: AppConfig) -> tuple[float, float]:
    """Rotate the canonical board frame by 180 degrees for black."""
    if cfg.robot_plays_white:
        return bx, by
    width = 8 * cfg.square_size_m
    return width - bx, width - by

def transform_point(point: tuple[float, float], homography: np.ndarray) -> tuple[float, float]:
    h = np.asarray(homography, dtype=float)
    if h.shape != (3, 3) or not np.isfinite(h).all():
        raise CalibrationError("Invalid homography")
    result = h @ np.array([point[0], point[1], 1.0])
    if not np.isfinite(result).all() or abs(result[2]) < 1e-12:
        raise CalibrationError("Invalid homogeneous point")
    return float(result[0] / result[2]), float(result[1] / result[2])

def pixel_to_board(point, homography):
    return transform_point(point, homography)

def board_to_pixel(point, homography):
    try:
        inverse = np.linalg.inv(homography)
    except (np.linalg.LinAlgError, ValueError) as exc:
        raise CalibrationError("Non-invertible homography") from exc
    return transform_point(point, inverse)

def square_to_arm_pose(square: Square, zone: StandingZone, z_offset_m: float,
                       calib: CalibrationData, cfg: AppConfig) -> Pose3D:
    try:
        c = calib.zones[zone]
    except KeyError as exc:
        raise CalibrationError(f"Missing calibration for {zone}") from exc
    bx, by = square_to_board(square, cfg)
    angle = math.radians(c.theta_deg)
    # Calibration is defined in the canonical a1 board frame.
    return Pose3D(c.tx + math.cos(angle)*bx - math.sin(angle)*by,
                  c.ty + math.sin(angle)*bx + math.cos(angle)*by,
                  c.z_board_m + z_offset_m)

def arm_to_board(pose: Pose3D, zone: StandingZone, calib: CalibrationData) -> tuple[float, float]:
    try:
        c = calib.zones[zone]
    except KeyError as exc:
        raise CalibrationError(f"Missing calibration for {zone}") from exc
    x, y = pose.x - c.tx, pose.y - c.ty
    angle = math.radians(c.theta_deg)
    return math.cos(angle)*x + math.sin(angle)*y, -math.sin(angle)*x + math.cos(angle)*y

def segment_intersects_board(start: Pose2D, end: Pose2D, cfg: AppConfig) -> bool:
    """Closed segment versus padded square board; touching is collision."""
    half = 4 * cfg.square_size_m + cfg.board_margin_m
    if not all(math.isfinite(v) for v in (start.x, start.y, end.x, end.y)):
        raise ValueError("Non-finite segment")
    t0, t1 = 0.0, 1.0
    for origin, delta in ((start.x, end.x-start.x), (start.y, end.y-start.y)):
        if delta == 0:
            if not -half <= origin <= half:
                return False
            continue
        a, b = sorted(((-half-origin)/delta, (half-origin)/delta))
        t0, t1 = max(t0, a), min(t1, b)
        if t0 > t1:
            return False
    return True

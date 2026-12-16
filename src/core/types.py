"""Shared contracts. Coordinates are metres, angles degrees, durations seconds."""
from dataclasses import dataclass, field
from enum import Enum
from typing import Literal
import numpy as np

Square = str
Frame = np.ndarray

class Color(Enum):
    WHITE = "white"
    BLACK = "black"

class StandingZone(Enum):
    NEAR_SIDE = "near_side"
    FAR_SIDE = "far_side"

@dataclass(frozen=True)
class Pose3D:
    x: float
    y: float
    z: float

@dataclass(frozen=True)
class Pose2D:
    x: float
    y: float
    yaw_deg: float

@dataclass(frozen=True)
class BoardGeometry:
    corners_px: tuple[tuple[float, float], ...]
    homography: np.ndarray
    square_centers_px: dict[Square, tuple[float, float]]

@dataclass(frozen=True)
class BoardState:
    occupancy: dict[Square, Color | None]
    pieces: dict[Square, str] | None = None
    confidence: dict[Square, float] = field(default_factory=dict)

@dataclass(frozen=True)
class AlignmentError:
    dx_m: float
    dy_m: float
    dyaw_deg: float
    tag_id: int
    confidence: float

@dataclass(frozen=True)
class ChessMove:
    uci: str
    from_square: Square
    to_square: Square
    piece: str
    color: Color
    is_capture: bool
    captured_square: Square | None
    captured_piece: str | None
    is_castling: bool
    rook_move: tuple[Square, Square] | None
    is_en_passant: bool
    promotion: str | None

@dataclass(frozen=True)
class MoveArm:
    pose: Pose3D
    pitch_deg: float
    duration_s: float

@dataclass(frozen=True)
class SetGripper:
    open: bool
    width_value: int | None = None

@dataclass(frozen=True)
class MoveArmNamed:
    pose_name: Literal["home", "observe", "carry"]

@dataclass(frozen=True)
class DriveVelocity:
    speed: float
    direction_deg: float
    yaw_rate: float
    duration_s: float

@dataclass(frozen=True)
class NavigateToZone:
    target_zone: StandingZone
    waypoints: tuple[Pose2D, ...]

@dataclass(frozen=True)
class AlignToZone:
    zone: StandingZone
    max_attempts: int
    tol_xy_m: float
    tol_yaw_deg: float

@dataclass(frozen=True)
class StopChassis:
    pass

@dataclass(frozen=True)
class Wait:
    seconds: float

RobotCommand = (MoveArm | SetGripper | MoveArmNamed | DriveVelocity |
                NavigateToZone | AlignToZone | StopChassis | Wait)

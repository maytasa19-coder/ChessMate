"""Typed configuration for the initial offline geometry layer."""
from dataclasses import dataclass
from pathlib import Path
import math
import yaml
from .errors import ConfigError, CalibrationError
from .types import StandingZone

def _read(path):
    try:
        data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeError, yaml.YAMLError) as exc:
        raise ConfigError(f"Cannot load {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ConfigError("Expected a YAML mapping")
    return data

def _number(value, name, minimum=None, strict=False):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ConfigError(f"{name} must be a finite number")
    if minimum is not None and (value < minimum or (strict and value == minimum)):
        raise ConfigError(f"{name} is below its allowed range")
    return float(value)

@dataclass(frozen=True)
class AppConfig:
    square_size_m: float
    board_margin_m: float
    robot_plays_white: bool
    zone_rank_boundary: int
    observation_zone: StandingZone
    transit_side: str

@dataclass(frozen=True)
class ZoneCalibration:
    tx: float
    ty: float
    theta_deg: float
    z_board_m: float
    x_axis_sign: int

@dataclass(frozen=True)
class CalibrationData:
    zones: dict[StandingZone, ZoneCalibration]

def load_config(path: str | Path) -> AppConfig:
    data = _read(path)
    try:
        board = data["board"]
        zones = data["zones"]
        white = data["robot_plays_white"]
        boundary = zones["rank_boundary"]
        side = zones["transit_side"]
        if not isinstance(white, bool):
            raise ConfigError("robot_plays_white must be boolean")
        if type(boundary) is not int or not 1 <= boundary <= 7:
            raise ConfigError("rank_boundary must be an integer from 1 to 7")
        if side not in ("left", "right"):
            raise ConfigError("transit_side must be left or right")
        return AppConfig(
            _number(board["square_size_m"], "square_size_m", 0, True),
            _number(board["margin_m"], "margin_m", 0),
            white, boundary, StandingZone(zones["observation_zone"]), side)
    except (KeyError, TypeError, ValueError) as exc:
        raise ConfigError(f"Invalid configuration: {exc}") from exc

def load_calibration(path: str | Path) -> CalibrationData:
    try:
        data = _read(path)
        zones = {}
        for zone in StandingZone:
            item = data["zones"][zone.value]
            sign = item["x_axis_sign"]
            if type(sign) is not int or sign not in (-1, 1):
                raise ConfigError("x_axis_sign must be +1 or -1")
            zones[zone] = ZoneCalibration(
                *(_number(item[k], k) for k in ("tx", "ty", "theta_deg", "z_board_m")),
                sign)
        return CalibrationData(zones)
    except (ConfigError, KeyError, TypeError, ValueError) as exc:
        raise CalibrationError(f"Invalid calibration: {exc}") from exc

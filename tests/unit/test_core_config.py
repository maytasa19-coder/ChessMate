from pathlib import Path
import pytest
import yaml
from src.core.config import load_config, load_calibration
from src.core.errors import ConfigError, CalibrationError
from src.core.types import StandingZone

ROOT = Path(__file__).resolve().parents[2]

def test_default_config():
    cfg = load_config(ROOT / "config/default.yaml")
    assert cfg.square_size_m > 0
    assert cfg.observation_zone == StandingZone.NEAR_SIDE

@pytest.mark.parametrize("key,value", [("square_size_m", 0), ("square_size_m", True),
                                       ("square_size_m", float("nan")), ("margin_m", -1)])
def test_invalid_board_values(tmp_path, key, value):
    data = yaml.safe_load((ROOT / "config/default.yaml").read_text())
    data["board"][key] = value
    path = tmp_path / "bad.yaml"
    path.write_text(yaml.safe_dump(data))
    with pytest.raises(ConfigError):
        load_config(path)

def test_missing_config(tmp_path):
    with pytest.raises(ConfigError):
        load_config(tmp_path / "missing.yaml")

def test_calibration_has_both_zones():
    calib = load_calibration(ROOT / "config/hand_eye_calibration.yaml")
    assert set(calib.zones) == set(StandingZone)

def test_missing_zone(tmp_path):
    path = tmp_path / "bad.yaml"
    path.write_text("zones: {}")
    with pytest.raises(CalibrationError):
        load_calibration(path)

"""Reference-based occupancy and color classification.

Requires an empty board and matching illumination/camera viewpoint.
Confidence is a heuristic, not a calibrated probability.
"""
from dataclasses import dataclass
from typing import Protocol
import cv2
import numpy as np
from src.core.types import BoardState, Color
from src.core.errors import VisionError
from .grid_mapper import square_crops

@dataclass(frozen=True)
class ClassifierConfig:
    pixel_delta: float = 18.0
    occupied_fraction: float = .12
    white_min_l: float = 145.0
    black_max_l: float = 110.0

    def __post_init__(self):
        if not (0<self.pixel_delta<=255 and 0<self.occupied_fraction<1 and
                0<=self.black_max_l<self.white_min_l<=255):
            raise ValueError("Invalid classifier thresholds")

class PieceClassifier(Protocol):
    def classify(self, board, empty_board) -> BoardState: ...

class OccupancyColorClassifier:
    def __init__(self, config=ClassifierConfig()):
        self.config=config

    def classify(self, board, empty_board):
        if board.shape != empty_board.shape:
            raise VisionError("Board and reference must have matching dimensions")
        current=square_crops(board)
        reference=square_crops(empty_board)
        occupancy,confidence={},{}
        cfg=self.config
        for square,crop in current.items():
            lab=cv2.cvtColor(crop,cv2.COLOR_BGR2LAB).astype(np.float32)
            base=cv2.cvtColor(reference[square],cv2.COLOR_BGR2LAB).astype(np.float32)
            mask=np.linalg.norm(lab-base,axis=2)>=cfg.pixel_delta
            fraction=float(mask.mean())
            if fraction<cfg.occupied_fraction:
                occupancy[square]=None
                confidence[square]=max(0.,1.-fraction/cfg.occupied_fraction)
                continue
            l=float(np.median(lab[:,:,0][mask]))
            middle=(cfg.white_min_l+cfg.black_max_l)/2
            occupancy[square]=Color.WHITE if l>=middle else Color.BLACK
            color_conf=min(1.,abs(l-middle)/max(1.,(cfg.white_min_l-cfg.black_max_l)/2))
            presence_conf=min(1.,(fraction-cfg.occupied_fraction)/cfg.occupied_fraction)
            confidence[square]=min(color_conf,presence_conf)
        return BoardState(occupancy=occupancy,confidence=confidence)

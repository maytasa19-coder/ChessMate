"""Image validation and optional illumination normalization."""
import cv2
import numpy as np
from src.core.errors import VisionError

def validate_frame(frame):
    if not isinstance(frame, np.ndarray) or frame.dtype != np.uint8 or frame.ndim != 3 or frame.shape[2] != 3 or min(frame.shape[:2]) < 16:
        raise VisionError("Expected a BGR uint8 image at least 16x16 pixels")
    return frame

def preprocess(frame, normalize=False):
    frame = validate_frame(frame)
    if not normalize:
        return frame.copy()
    lab = cv2.cvtColor(frame, cv2.COLOR_BGR2LAB)
    lab[:, :, 0] = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(lab[:, :, 0])
    return cv2.cvtColor(lab, cv2.COLOR_LAB2BGR)

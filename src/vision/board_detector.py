"""Board homography with explicit corner override and automatic candidates."""
import cv2
import numpy as np
from src.core.types import BoardGeometry
from src.core.errors import VisionError
from .preprocess import validate_frame

def order_corners(points):
    pts = np.asarray(points, dtype=np.float32)
    if pts.shape != (4, 2) or not np.isfinite(pts).all():
        raise VisionError("Four finite board corners are required")
    centre = pts.mean(axis=0)
    pts = pts[np.argsort(np.arctan2(pts[:, 1]-centre[1], pts[:, 0]-centre[0]))]
    pts = np.roll(pts, -int(np.argmin(pts.sum(axis=1))), axis=0)
    if not cv2.isContourConvex(pts) or cv2.contourArea(pts) < 100:
        raise VisionError("Board corners must form a convex quadrilateral")
    return pts

def _geometry(corners, size, white_at_bottom):
    pts = order_corners(corners)
    if not white_at_bottom:
        pts = np.roll(pts, 2, axis=0)
    target = np.array([[0,0],[size-1,0],[size-1,size-1],[0,size-1]], np.float32)
    h = cv2.getPerspectiveTransform(pts, target)
    if not np.isfinite(h).all() or abs(np.linalg.det(h)) < 1e-12:
        raise VisionError("Degenerate board homography")
    grid = np.array([[(c+.5)*size/8,(r+.5)*size/8] for r in range(8) for c in range(8)], np.float32)
    pixel = cv2.perspectiveTransform(grid.reshape(-1,1,2), np.linalg.inv(h)).reshape(-1,2)
    centres = {f"{chr(97+c)}{8-r}": tuple(map(float,pixel[r*8+c])) for r in range(8) for c in range(8)}
    return BoardGeometry(tuple(map(tuple,pts.tolist())), h, centres)

def warp_board(frame, geometry, size=640):
    return cv2.warpPerspective(validate_frame(frame), geometry.homography, (size,size))

def _checker_score(image):
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    cell = image.shape[0]//8
    values = np.array([[np.median(gray[r*cell+3:r*cell+cell//4, c*cell+3:c*cell+cell//4]) for c in range(8)] for r in range(8)])
    parity = np.indices((8,8)).sum(axis=0)%2
    a,b = values[parity==0],values[parity==1]
    return abs(float(a.mean()-b.mean())) / (1+float(a.std()+b.std()))

def detect_board(frame, corners=None, size=640, white_at_bottom=True):
    """Corners are outer board corners; orientation must be supplied by caller."""
    frame = validate_frame(frame)
    if size < 128 or size % 8:
        raise ValueError("size must be a multiple of 8 and at least 128")
    if corners is not None:
        return _geometry(corners,size,white_at_bottom)
    gray = cv2.cvtColor(frame,cv2.COLOR_BGR2GRAY)
    found, inner = cv2.findChessboardCornersSB(gray,(7,7))
    if found:
        # Extrapolate one square from the inner grid to the outer board.
        model = np.array([(c,r) for r in range(1,8) for c in range(1,8)],np.float32)
        h,_ = cv2.findHomography(model,inner.reshape(-1,2))
        if h is not None:
            outer = cv2.perspectiveTransform(np.array([[[0,0],[8,0],[8,8],[0,8]]],np.float32),h)[0]
            try:
                g = _geometry(outer,size,white_at_bottom)
                if _checker_score(warp_board(frame,g,size)) >= 1.5:
                    return g
            except VisionError:
                pass
    edges = cv2.Canny(cv2.GaussianBlur(gray,(5,5),0),40,120)
    edges = cv2.morphologyEx(edges,cv2.MORPH_CLOSE,np.ones((5,5),np.uint8))
    contours,_ = cv2.findContours(edges,cv2.RETR_LIST,cv2.CHAIN_APPROX_SIMPLE)
    candidates = []
    for contour in sorted(contours,key=cv2.contourArea,reverse=True)[:40]:
        if cv2.contourArea(contour) < frame.shape[0]*frame.shape[1]*.08:
            continue
        poly = cv2.approxPolyDP(contour,.025*cv2.arcLength(contour,True),True)
        if len(poly)!=4:
            continue
        try:
            g = _geometry(poly.reshape(4,2),size,white_at_bottom)
            score = _checker_score(warp_board(frame,g,size))
            candidates.append((score,g))
        except VisionError:
            continue
    if candidates:
        score,g = max(candidates,key=lambda item:item[0])
        if score >= 1.5:
            return g
    raise VisionError("Board not confidently found; provide four calibrated corners")

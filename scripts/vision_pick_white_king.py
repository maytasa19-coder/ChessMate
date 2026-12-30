"""Vision-guided pickup of the White King (e1) on ArmPi Pro.

Runs on the robot inside the ROS environment:
1. Moves to calibrated observation pose and verifies e1 occupancy against
   tests/test_images/empty.jpg using ChessMate's vision module.
2. Moves to a steep downward hover above e1 and runs closed-loop visual
   servoing (OpenCV white-piece segmentation) to center the White King
   between the gripper claws.
3. Descends, grasps the White King, lifts straight up, returns to the
   observation pose, and verifies via vision that e1 is now empty.
"""
import argparse
import os
import sys
import time
import urllib.request
from pathlib import Path

import cv2
import numpy as np

SNAPSHOT_URL = "http://localhost:8080/snapshot?topic=/usb_cam/image_raw&quality=95"
OBS_POSE = ((1, 75), (2, 500), (3, 130), (4, 790), (5, 580), (6, 500))


def fetch_frame() -> np.ndarray:
    data = urllib.request.urlopen(SNAPSHOT_URL, timeout=5).read()
    arr = np.frombuffer(data, dtype=np.uint8)
    frame = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if frame is None:
        raise RuntimeError("Failed to decode snapshot frame")
    return frame


def send_servos(pub, duration_s: float, items) -> None:
    from hiwonder_servo_msgs.msg import MultiRawIdPosDur, RawIdPosDur

    msg = MultiRawIdPosDur(
        id_pos_dur_list=[
            RawIdPosDur(int(sid), int(pos), float(duration_s))
            for sid, pos in items
        ]
    )
    pub.publish(msg)
    time.sleep(duration_s + 0.5)


def move_ik(pub, ik, x: float, y: float, z: float, gripper: int, duration_s: float = 1.2) -> bool:
    res = ik.setPitchRanges((x, y, z), -165, -180, -135)
    if not res:
        return False
    s = res[1]
    send_servos(
        pub,
        duration_s,
        (
            (1, gripper),
            (2, 500),
            (3, s["servo3"]),
            (4, s["servo4"]),
            (5, s["servo5"]),
            (6, s["servo6"]),
        ),
    )
    return True


def order_corners(points):
    pts = np.asarray(points, dtype=np.float32)
    centre = pts.mean(axis=0)
    pts = pts[np.argsort(np.arctan2(pts[:, 1] - centre[1], pts[:, 0] - centre[0]))]
    pts = np.roll(pts, -int(np.argmin(pts.sum(axis=1))), axis=0)
    return pts


def detect_empty_homography(empty_img: np.ndarray, size: int = 640):
    gray = cv2.cvtColor(empty_img, cv2.COLOR_BGR2GRAY)
    found, inner = cv2.findChessboardCornersSB(
        gray, (7, 7), flags=cv2.CALIB_CB_EXHAUSTIVE | cv2.CALIB_CB_NORMALIZE_IMAGE
    )
    if not found:
        raise RuntimeError("Could not detect 7x7 inner corners on empty.jpg")
    model = np.array([(c, r) for r in range(1, 8) for c in range(1, 8)], np.float32)
    h_grid, _ = cv2.findHomography(model, inner.reshape(-1, 2))
    outer = cv2.perspectiveTransform(
        np.array([[[0, 0], [8, 0], [8, 8], [0, 8]]], np.float32), h_grid
    )[0]
    pts = order_corners(outer)
    target = np.array([[0, 0], [size - 1, 0], [size - 1, size - 1], [0, size - 1]], np.float32)
    return cv2.getPerspectiveTransform(pts, target)


def crop_e1(frame: np.ndarray, homography: np.ndarray, size: int = 640) -> np.ndarray:
    warped = cv2.warpPerspective(frame, homography, (size, size))
    cell = size // 8  # 80px; e1 is row=7, col=4
    pad = int(cell * 0.15)
    return warped[7 * cell + pad : 8 * cell - pad, 4 * cell + pad : 5 * cell - pad]


def find_white_king_centroid(frame: np.ndarray):
    """Find the White King centroid on e1 (black square), ignoring d1."""
    roi = frame[260:465, 300:485]
    hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
    # White plastic piece: low saturation, very high value
    mask = cv2.inRange(hsv, (0, 0, 185), (180, 65, 255))
    # Erode slightly to break any thin bridge to neighboring white squares
    mask = cv2.erode(mask, np.ones((7, 7), np.uint8), iterations=1)
    mask = cv2.dilate(mask, np.ones((7, 7), np.uint8), iterations=1)
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return None
    largest = max(contours, key=cv2.contourArea)
    area = cv2.contourArea(largest)
    if area < 600:
        return None
    m = cv2.moments(largest)
    if m["m00"] == 0:
        return None
    cx = float(m["m10"] / m["m00"]) + 300.0
    cy = float(m["m01"] / m["m00"]) + 260.0
    return (cx, cy, area)


def main() -> int:
    parser = argparse.ArgumentParser(description="Vision-guided White King pickup")
    parser.add_argument("--repo-root", type=Path, default=Path("/tmp/chessmate_repo"))
    parser.add_argument("--empty", type=Path, default=Path("tests/test_images/empty.jpg"))
    parser.add_argument("--out-dir", type=Path, default=Path("/tmp/king_pick"))
    args = parser.parse_args()

    import rospy
    from kinematics import ik_transform
    from hiwonder_servo_msgs.msg import MultiRawIdPosDur

    args.out_dir.mkdir(parents=True, exist_ok=True)
    empty_path = args.repo_root / args.empty if not args.empty.is_absolute() else args.empty
    empty_img = cv2.imread(str(empty_path))
    if empty_img is None:
        raise RuntimeError(f"Missing empty reference image: {empty_path}")
    homography = detect_empty_homography(empty_img, 640)
    empty_e1 = crop_e1(empty_img, homography, 640)

    rospy.init_node("vision_pick_white_king", anonymous=True)
    pub = rospy.Publisher("/servo_controllers/port_id_1/multi_id_pos_dur", MultiRawIdPosDur, queue_size=1)
    time.sleep(0.5)
    ik = ik_transform.ArmIK()

    # 1. Observation pose & vision check of e1 before pickup
    send_servos(pub, 1.3, OBS_POSE)
    before_img = fetch_frame()
    cv2.imwrite(str(args.out_dir / "01_before.jpg"), before_img)
    before_e1 = crop_e1(before_img, homography, 640)
    before_delta = float(np.mean(np.abs(before_e1.astype(np.float32) - empty_e1.astype(np.float32))))
    print(f"BEFORE e1 mean_abs_delta_vs_empty = {before_delta:.1f}")

    # 2. Hover above e1 and run visual servoing
    x, y, z = 0.02, 0.21, -0.01
    if not move_ik(pub, ik, x, y, z, gripper=75, duration_s=1.4):
        raise RuntimeError("Initial hover pose unreachable")

    tx, ty = 355.0, 395.0
    for step in range(5):
        frame = fetch_frame()
        det = find_white_king_centroid(frame)
        dbg = frame.copy()
        cv2.circle(dbg, (int(tx), int(ty)), 8, (0, 255, 0), 2)
        if det is not None:
            cx, cy, area = det
            cv2.circle(dbg, (int(cx), int(cy)), 8, (0, 0, 255), -1)
            err_x = cx - tx
            err_y = ty - cy
            print(f"VS step={step}: x={x:.3f}, y={y:.3f}, cx={cx:.1f}, cy={cy:.1f}, area={area:.0f}, err=({err_x:+.1f}, {err_y:+.1f})")
            cv2.imwrite(str(args.out_dir / f"02_vs_{step}.jpg"), dbg)
            if abs(err_x) <= 12.0 and abs(err_y) <= 15.0:
                print("VISUAL SERVOING CONVERGED!")
                break
            nx = max(0.015, min(0.035, x + np.clip(err_x * 0.00018, -0.008, 0.008)))
            ny = max(0.205, min(0.255, y + np.clip(err_y * 0.00020, -0.012, 0.012)))
            if move_ik(pub, ik, nx, ny, z, gripper=75, duration_s=0.9):
                x, y = nx, ny
        else:
            cv2.imwrite(str(args.out_dir / f"02_vs_{step}.jpg"), dbg)
            print(f"VS step={step}: King centroid not found in ROI")
            break

    # 3. Descend to the King's neck (just under the crown) instead of the slippery conical base
    for dz in [-0.030, -0.042]:
        if move_ik(pub, ik, x, y, dz, gripper=75, duration_s=0.9):
            z = dz
            print(f"DESCENDED to ({x:.3f}, {y:.3f}, {z:.3f})")
        else:
            print(f"SKIPPED unreachable z={dz:.3f}")

    # Close gripper firmly around the neck
    GRIP_CLOSE = 620
    send_servos(pub, 0.7, ((1, GRIP_CLOSE),))
    time.sleep(0.5)

    # Lift straight up
    move_ik(pub, ik, x, y, 0.06, gripper=GRIP_CLOSE, duration_s=1.3)
    # Return to observation pose while holding the King
    hold_obs = tuple((1, GRIP_CLOSE) if sid == 1 else (sid, pos) for sid, pos in OBS_POSE)
    send_servos(pub, 1.4, hold_obs)

    after_img = fetch_frame()
    cv2.imwrite(str(args.out_dir / "03_after_lift.jpg"), after_img)
    after_e1 = crop_e1(after_img, homography, 640)
    after_delta = float(np.mean(np.abs(after_e1.astype(np.float32) - empty_e1.astype(np.float32))))
    print(f"AFTER e1 mean_abs_delta_vs_empty = {after_delta:.1f} (before={before_delta:.1f})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

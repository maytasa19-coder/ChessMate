"""Automatic chessboard + chassis alignment and calibration for ArmPi Pro.

Uses verified ROS topics on the robot:
- /servo_controllers/port_id_1/multi_id_pos_dur (hiwonder_servo_msgs/MultiRawIdPosDur)
- /chassis_control/set_velocity (chassis_control/SetVelocity: velocity, direction_deg, angular)
  - 90 deg = forward, 270 deg = backward, 0 deg = right, 180 deg = left
- http://localhost:8080/snapshot?topic=/usb_cam/image_raw&quality=95

Workflow:
1. Move the arm to the calibrated observation pose (1=75, 2=500, 3=130, 4=790, 5=580, 6=500).
2. Capture a frame and detect the 7x7 inner chessboard corners (extrapolated to outer corners).
3. If --align-chassis is enabled, pulse the mecanum wheels in short, safe increments
   (strafe left/right, forward/backward, and yaw) until the board is centered, level,
   and at the target pickup distance (bottom edge y ~ 365px, top edge y >= 15px).
4. Save the clean reference photo to tests/test_images/empty.jpg and write the
   calibrated outer pixel corners & estimated board frame to config/board_calibration.yaml.
"""
import argparse
import math
import sys
import time
import urllib.request
from pathlib import Path

import cv2
import numpy as np
import yaml

SNAPSHOT_URL = "http://localhost:8080/snapshot?topic=/usb_cam/image_raw&quality=95"
OBS_POSE = ((1, 75), (2, 500), (3, 130), (4, 790), (5, 580), (6, 500))

# Target framing in 640x480 observation image (matches verified 2026-12-30 pickup pose)
TARGET_CENTER_X = 320.0
TARGET_BOTTOM_Y = 365.0
MIN_TOP_Y = 15.0


def fetch_frame(url: str = SNAPSHOT_URL, timeout: float = 5.0) -> np.ndarray:
    data = urllib.request.urlopen(url, timeout=timeout).read()
    arr = np.frombuffer(data, dtype=np.uint8)
    frame = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if frame is None:
        raise RuntimeError(f"Failed to decode JPEG snapshot from {url}")
    return frame


def order_corners(points: np.ndarray) -> np.ndarray:
    pts = np.asarray(points, dtype=np.float32)
    centre = pts.mean(axis=0)
    pts = pts[np.argsort(np.arctan2(pts[:, 1] - centre[1], pts[:, 0] - centre[0]))]
    pts = np.roll(pts, -int(np.argmin(pts.sum(axis=1))), axis=0)
    return pts  # [top-left(a8), top-right(h8), bottom-right(h1), bottom-left(a1)]


def detect_outer_corners(frame: np.ndarray):
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    found, inner = cv2.findChessboardCornersSB(
        gray, (7, 7), flags=cv2.CALIB_CB_EXHAUSTIVE | cv2.CALIB_CB_NORMALIZE_IMAGE
    )
    if not found:
        return None
    model = np.array([(c, r) for r in range(1, 8) for c in range(1, 8)], np.float32)
    h, _ = cv2.findHomography(model, inner.reshape(-1, 2))
    if h is None:
        return None
    outer = cv2.perspectiveTransform(
        np.array([[[0, 0], [8, 0], [8, 8], [0, 8]]], np.float32), h
    )[0]
    return order_corners(outer)


def compute_alignment_metrics(corners: np.ndarray) -> dict:
    tl, tr, br, bl = corners
    center_x = float((bl[0] + br[0]) / 2.0)
    bottom_y = float((bl[1] + br[1]) / 2.0)
    top_y = float(min(tl[1], tr[1]))
    dx = float(br[0] - bl[0])
    dy = float(br[1] - bl[1])
    tilt_deg = math.degrees(math.atan2(dy, dx))
    return {
        "center_x": center_x,
        "bottom_y": bottom_y,
        "top_y": top_y,
        "tilt_deg": tilt_deg,
        "err_x_px": center_x - TARGET_CENTER_X,
        "err_y_px": TARGET_BOTTOM_Y - bottom_y,
    }


def send_arm_pose(arm_pub, pose, duration_s: float = 1.2) -> None:
    from hiwonder_servo_msgs.msg import MultiRawIdPosDur, RawIdPosDur

    msg = MultiRawIdPosDur(
        id_pos_dur_list=[
            RawIdPosDur(int(sid), int(pos), float(duration_s))
            for sid, pos in pose
        ]
    )
    arm_pub.publish(msg)
    time.sleep(duration_s + 0.6)


def pulse_chassis(vel_pub, velocity: float, direction_deg: float, angular: float, pulse_s: float) -> None:
    vel_pub.publish(float(velocity), float(direction_deg), float(angular))
    time.sleep(pulse_s)
    vel_pub.publish(0.0, 0.0, 0.0)
    time.sleep(0.45)


def align_chassis_to_board(vel_pub, snapshot_url: str, max_steps: int = 10) -> np.ndarray:
    """Pulse mecanum chassis until the empty board is centered and at target distance."""
    for step in range(max_steps):
        frame = fetch_frame(snapshot_url)
        corners = detect_outer_corners(frame)
        if corners is None:
            print(f"[step {step}] Board not detected; backing up slightly (270 deg)...")
            pulse_chassis(vel_pub, velocity=35.0, direction_deg=270.0, angular=0.0, pulse_s=0.18)
            continue

        m = compute_alignment_metrics(corners)
        print(
            f"[step {step}] center_x={m['center_x']:.1f} (err={m['err_x_px']:+.1f}), "
            f"bottom_y={m['bottom_y']:.1f} (err={m['err_y_px']:+.1f}), "
            f"top_y={m['top_y']:.1f}, tilt={m['tilt_deg']:+.2f} deg"
        )

        if (
            abs(m["err_x_px"]) <= 22.0
            and abs(m["err_y_px"]) <= 18.0
            and m["top_y"] >= MIN_TOP_Y
            and abs(m["tilt_deg"]) <= 2.5
        ):
            print("Chassis alignment converged!")
            return corners

        # Priority 1: fix yaw tilt so forward/strafe axes align with board
        if abs(m["tilt_deg"]) > 2.5:
            ang = -0.18 if m["tilt_deg"] > 0 else 0.18
            pulse_chassis(vel_pub, velocity=0.0, direction_deg=0.0, angular=ang, pulse_s=0.12)
            continue

        # Priority 2: strafe left/right to center horizontally
        if abs(m["err_x_px"]) > 22.0:
            # Board appears right of center -> robot needs to strafe right (0 deg)
            direction = 0.0 if m["err_x_px"] > 0 else 180.0
            pulse_chassis(vel_pub, velocity=35.0, direction_deg=direction, angular=0.0, pulse_s=0.14)
            continue

        # Priority 3: drive forward/backward to reach pickup distance without clipping top
        if m["top_y"] < MIN_TOP_Y or m["err_y_px"] < -18.0:
            # Too close -> back up (270 deg)
            pulse_chassis(vel_pub, velocity=35.0, direction_deg=270.0, angular=0.0, pulse_s=0.15)
        elif m["err_y_px"] > 18.0:
            # Too far -> move forward (90 deg)
            pulse_chassis(vel_pub, velocity=35.0, direction_deg=90.0, angular=0.0, pulse_s=0.15)

    frame = fetch_frame(snapshot_url)
    corners = detect_outer_corners(frame)
    if corners is None:
        raise RuntimeError("Failed to detect chessboard after chassis alignment")
    return corners


def save_calibration(
    corners: np.ndarray,
    frame: np.ndarray,
    empty_out: Path,
    yaml_out: Path,
    debug_out: Path,
    square_size_m: float = 0.04,
) -> None:
    empty_out.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(empty_out), frame)

    dbg = frame.copy()
    labels = ["a8", "h8", "h1", "a1"]
    for label, pt in zip(labels, corners):
        cv2.circle(dbg, (int(pt[0]), int(pt[1])), 6, (0, 255, 0), -1)
        cv2.putText(dbg, label, (int(pt[0]) + 6, int(pt[1]) - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2)
    cv2.polylines(dbg, [corners.astype(np.int32)], True, (0, 255, 0), 2)
    debug_out.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(debug_out), dbg)

    m = compute_alignment_metrics(corners)
    payload = {
        "observation_pose": {f"servo{sid}": pos for sid, pos in OBS_POSE},
        "image_size": [int(frame.shape[1]), int(frame.shape[0])],
        "outer_corners_px": {
            label: [round(float(pt[0]), 2), round(float(pt[1]), 2)]
            for label, pt in zip(labels, corners)
        },
        "alignment_metrics": {k: round(float(v), 3) for k, v in m.items()},
        "board": {"square_size_m": float(square_size_m)},
    }
    yaml_out.parent.mkdir(parents=True, exist_ok=True)
    yaml_out.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Auto-align ArmPi Pro chassis and calibrate chessboard.")
    parser.add_argument("--align-chassis", action="store_true", help="Move mecanum wheels in short pulses to align.")
    parser.add_argument("--max-steps", type=int, default=10, help="Max chassis alignment pulses.")
    parser.add_argument("--empty-out", type=Path, default=Path("tests/test_images/empty.jpg"))
    parser.add_argument("--yaml-out", type=Path, default=Path("config/board_calibration.yaml"))
    parser.add_argument("--debug-out", type=Path, default=Path("/tmp/auto_calibrate_debug.jpg"))
    parser.add_argument("--url", default=SNAPSHOT_URL)
    args = parser.parse_args()

    import rospy
    from chassis_control.msg import SetVelocity
    from hiwonder_servo_msgs.msg import MultiRawIdPosDur

    rospy.init_node("chessmate_auto_calibrate", anonymous=True)
    arm_pub = rospy.Publisher("/servo_controllers/port_id_1/multi_id_pos_dur", MultiRawIdPosDur, queue_size=1)
    vel_pub = rospy.Publisher("/chassis_control/set_velocity", SetVelocity, queue_size=1)
    rospy.on_shutdown(lambda: vel_pub.publish(0.0, 0.0, 0.0))
    time.sleep(0.5)

    print("Moving arm to calibrated observation pose...")
    send_arm_pose(arm_pub, OBS_POSE, duration_s=1.2)

    if args.align_chassis:
        corners = align_chassis_to_board(vel_pub, args.url, max_steps=args.max_steps)
    else:
        frame = fetch_frame(args.url)
        corners = detect_outer_corners(frame)
        if corners is None:
            raise RuntimeError("Board not detected; reposition robot or re-run with --align-chassis")

    frame = fetch_frame(args.url)
    save_calibration(corners, frame, args.empty_out, args.yaml_out, args.debug_out)
    print(f"Saved empty reference to {args.empty_out} and calibration to {args.yaml_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

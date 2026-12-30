"""Move the ArmPi Pro camera arm to a full-board observation pose and capture.

Uses verified ROS topics from the robot:
- /servo_controllers/port_id_1/multi_id_pos_dur (hiwonder_servo_msgs/MultiRawIdPosDur)
  NOTE: RawIdPosDur.duration is float64 SECONDS (not milliseconds).
- http://localhost:8080/snapshot?topic=/usb_cam/image_raw&quality=95
"""
import argparse
import sys
import time
import urllib.request
from pathlib import Path

DEFAULT_SNAPSHOT_URL = "http://localhost:8080/snapshot?topic=/usb_cam/image_raw&quality=95"
# Calibrated observation pose verified on 2026-12-30 (all 64 squares & 32 pieces visible, zero gripper overlap)
DEFAULT_OBSERVATION_POSE = (
    (1, 75),   # gripper open
    (2, 500),  # wrist roll centered
    (3, 130),  # wrist pitch framing full board with clear top/bottom margins
    (4, 790),  # elbow raised slightly for cleaner pawn visibility
    (5, 580),  # shoulder lifted for overhead perspective
    (6, 500),  # base yaw centered
)


def move_servos(pose, duration_s: float) -> None:
    import rospy
    from hiwonder_servo_msgs.msg import MultiRawIdPosDur, RawIdPosDur

    rospy.init_node("chessmate_frame_board", anonymous=True)
    pub = rospy.Publisher(
        "/servo_controllers/port_id_1/multi_id_pos_dur",
        MultiRawIdPosDur,
        queue_size=1,
    )
    time.sleep(0.5)
    msg = MultiRawIdPosDur(
        id_pos_dur_list=[
            RawIdPosDur(int(servo_id), int(position), float(duration_s))
            for servo_id, position in pose
        ]
    )
    pub.publish(msg)
    time.sleep(duration_s + 0.6)


def capture_snapshot(url: str, output: Path, timeout: float = 5.0) -> int:
    with urllib.request.urlopen(url, timeout=timeout) as response:
        data = response.read()
    if not data.startswith(b"\xff\xd8"):
        raise RuntimeError(f"Unexpected non-JPEG response from {url}")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(data)
    return len(data)


def main() -> int:
    parser = argparse.ArgumentParser(description="Position ArmPi Pro arm for full-board capture.")
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("tests/test_images/captures/position_full.jpg"),
    )
    parser.add_argument("--pitch", type=int, default=140, help="Servo ID 3 pulse (default: 140)")
    parser.add_argument("--duration", type=float, default=1.0, help="Move duration in seconds")
    parser.add_argument("--url", default=DEFAULT_SNAPSHOT_URL)
    parser.add_argument(
        "--sweep",
        action="store_true",
        help="Sweep wrist pitch (ID 3) from 120 to 180 in steps of 15 and capture each frame",
    )
    args = parser.parse_args()

    if not (0 <= args.pitch <= 1000):
        print(f"Invalid --pitch {args.pitch}: must be within [0, 1000].", file=sys.stderr)
        return 2

    if args.sweep:
        for p in range(120, 181, 15):
            pose = tuple((sid, p if sid == 3 else pos) for sid, pos in DEFAULT_OBSERVATION_POSE)
            move_servos(pose, args.duration)
            out = args.output.with_name(f"{args.output.stem}_id3_{p}{args.output.suffix}")
            n = capture_snapshot(args.url, out)
            print(f"pitch={p}: saved {n} bytes to {out}")
        move_servos(DEFAULT_OBSERVATION_POSE, args.duration)
        return 0

    pose = tuple((sid, args.pitch if sid == 3 else pos) for sid, pos in DEFAULT_OBSERVATION_POSE)
    move_servos(pose, args.duration)
    n = capture_snapshot(args.url, args.output)
    print(f"pitch={args.pitch}: saved {n} bytes to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

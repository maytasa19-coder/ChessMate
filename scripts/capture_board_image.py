"""Capture a chessboard snapshot from the ArmPi Pro camera.

Uses the running ROS web_video_server snapshot endpoint by default so it does
not interrupt usb_cam_node holding /dev/video0.
"""
import argparse
import sys
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

DEFAULT_SNAPSHOT_URL = "http://localhost:8080/snapshot?topic=/usb_cam/image_raw&quality=95"
DEFAULT_OUTPUT_DIR = Path("tests/test_images/captures")


def capture_from_web_video_server(url: str, timeout: float = 5.0) -> bytes:
    with urllib.request.urlopen(url, timeout=timeout) as response:
        data = response.read()
    if not data.startswith(b"\xff\xd8"):
        raise RuntimeError(f"Unexpected non-JPEG response from {url}")
    return data


def capture_from_opencv(device_index: int = 0) -> bytes:
    import cv2

    cap = cv2.VideoCapture(device_index)
    try:
        ret, frame = cap.read()
        if not ret or frame is None:
            raise RuntimeError(f"Failed to read frame from camera device {device_index}")
        ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 95])
        if not ok:
            raise RuntimeError("Failed to encode frame as JPEG")
        return buf.tobytes()
    finally:
        cap.release()


def main() -> int:
    parser = argparse.ArgumentParser(description="Capture a chessboard image from the robot camera.")
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Output JPEG path (defaults to tests/test_images/captures/<timestamp>.jpg)",
    )
    parser.add_argument(
        "--url",
        default=DEFAULT_SNAPSHOT_URL,
        help="web_video_server snapshot URL",
    )
    parser.add_argument(
        "--device",
        type=int,
        default=0,
        help="Fallback OpenCV camera index if web_video_server is unavailable",
    )
    args = parser.parse_args()

    output = args.output
    if output is None:
        stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        output = DEFAULT_OUTPUT_DIR / f"board_{stamp}.jpg"
    output.parent.mkdir(parents=True, exist_ok=True)

    try:
        data = capture_from_web_video_server(args.url)
        source = args.url
    except (urllib.error.URLError, TimeoutError, RuntimeError) as exc:
        print(f"Snapshot endpoint unavailable ({exc}); falling back to OpenCV device {args.device}.", file=sys.stderr)
        data = capture_from_opencv(args.device)
        source = f"opencv:{args.device}"

    output.write_bytes(data)
    print(f"Saved {len(data)} bytes from {source} to {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

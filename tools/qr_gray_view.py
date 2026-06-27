"""Live viewer for the firmware's QR_DEBUG_STREAM mode.

Flash the `qr_debug` env, then run this to inspect the exact QVGA grayscale
frames that the device feeds to quirc:

    pio run -e qr_debug -t upload
    python receiver/qr_gray_view.py --port COM5

Device frame format:
    QFRAME <w> <h> <min> <max> <mean> <quirc_count> <base64-gray-bytes>

Keys:
    q   quit
    s   save current grayscale frame as PNG
"""

from __future__ import annotations

import argparse
import base64
import sys
import time
from pathlib import Path

import cv2
import numpy as np
import serial

try:
    from pyzbar import pyzbar  # type: ignore

    _HAVE_PYZBAR = True
except Exception:
    _HAVE_PYZBAR = False


class QrProbe:
    def __init__(self) -> None:
        self.backend = "pyzbar" if _HAVE_PYZBAR else "opencv"
        self._cv = None if _HAVE_PYZBAR else cv2.QRCodeDetector()

    def detect(self, gray: np.ndarray):
        if self.backend == "pyzbar":
            results = pyzbar.decode(gray)
            if not results:
                return None, None, False
            r = results[0]
            pts = np.array([(p.x, p.y) for p in r.polygon], dtype=np.int32)
            return r.data.decode("utf-8", errors="replace"), pts, False

        data, points, _ = self._cv.detectAndDecode(gray)
        if points is not None:
            pts = points.reshape(-1, 2).astype(np.int32)
            if data:
                return data, pts, False
            return None, pts, True
        return None, None, False


def parse_qframe(line: bytes):
    parts = line.strip().split(maxsplit=7)
    if len(parts) != 8 or parts[0] != b"QFRAME":
        return None
    width = int(parts[1])
    height = int(parts[2])
    min_val = int(parts[3])
    max_val = int(parts[4])
    mean_val = int(parts[5])
    quirc_count = int(parts[6])
    raw = base64.b64decode(parts[7])
    expected = width * height
    if len(raw) < expected:
        return None
    gray = np.frombuffer(raw[:expected], dtype=np.uint8).reshape((height, width))
    return width, height, min_val, max_val, mean_val, quirc_count, gray


def main() -> None:
    ap = argparse.ArgumentParser(description="SentinelEdge QR grayscale debug viewer")
    ap.add_argument("--port", required=True, help="Serial port, e.g. COM5 or /dev/ttyACM0")
    ap.add_argument("--baud", type=int, default=115200)
    ap.add_argument("--save-dir", default=".")
    args = ap.parse_args()

    save_dir = Path(args.save_dir)
    save_dir.mkdir(parents=True, exist_ok=True)

    probe = QrProbe()
    ser = serial.Serial(args.port, args.baud, timeout=2)
    print(f"reading from {args.port} - QR backend: {probe.backend}")
    print("keys (in window): q quit | s save frame")

    frames = 0
    decodes = 0
    last_payload = None
    last_gray = None

    while True:
        line = ser.readline()
        if not line:
            continue
        parsed = parse_qframe(line)
        if parsed is None:
            sys.stdout.write(line.decode("utf-8", errors="replace"))
            sys.stdout.flush()
            continue

        width, height, min_val, max_val, mean_val, quirc_count, gray = parsed
        last_gray = gray.copy()
        frames += 1

        payload, points, seen = probe.detect(gray)
        if payload is not None:
            decodes += 1
            if payload != last_payload:
                print(f"[decode] {payload}")
                last_payload = payload

        view = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
        if points is not None and len(points) >= 4:
            color = (0, 255, 0) if payload is not None else (0, 200, 255)
            cv2.polylines(view, [points], True, color, 2, cv2.LINE_AA)

        if payload is not None:
            status, color = f"HOST QR OK {payload[:34]}", (0, 255, 0)
        elif seen:
            status, color = "HOST QR SEEN (no decode)", (0, 200, 255)
        else:
            status, color = "HOST NO QR", (0, 0, 255)

        cv2.putText(view, status, (6, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 1, cv2.LINE_AA)
        cv2.putText(
            view,
            f"frame {frames} decoded {decodes} {width}x{height} min/max/mean {min_val}/{max_val}/{mean_val} quirc {quirc_count}",
            (6, 38),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.42,
            (0, 255, 0),
            1,
            cv2.LINE_AA,
        )
        cv2.imshow("SentinelEdge QR grayscale", view)

        key = cv2.waitKey(1) & 0xFF
        if key == ord("q"):
            break
        if key == ord("s") and last_gray is not None:
            path = save_dir / f"qrgray_{int(time.time())}_{frames}.png"
            cv2.imwrite(str(path), last_gray)
            print(f"[saved] {path}")

    ser.close()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()

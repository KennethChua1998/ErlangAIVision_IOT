"""Live viewer + QR decode probe for the firmware's CAM_DEBUG_STREAM mode.

Flash the `cam_debug` env (pio run -e cam_debug -t upload), then run this to see
exactly what the camera sees over USB serial -- no Wi-Fi needed. Use it to fix
focus, lighting, aim, and -- most importantly -- to confirm the pairing QR
actually decodes from the same frames the firmware's scanner receives.

    pip install pyserial opencv-python numpy
    pip install pyzbar            # optional: more robust decode than OpenCV's

    python cam_serial_view.py --port COM5

The device emits one frame per line as "FRAME <base64-jpeg>"; any other line is
a device log and is printed to the console.

On-screen overlay (top-left status line):
    QR OK <payload>     green  -- decoded; payload is printed to the console too
    QR SEEN (no decode) amber  -- finder pattern found but not decodable
                                  (focus / glare / too small / too far)
    NO QR               red    -- nothing QR-like in frame (framing / distance)

Keys (focus the image window):
    q   quit
    g   toggle grayscale view -- mimics what quirc sees, exposes low contrast
    s   save the current frame to --save-dir for offline analysis
"""

from __future__ import annotations

import argparse
import base64
import sys
import time

import cv2
import numpy as np
import serial

# pyzbar decodes noisy/low-res QR far more reliably than OpenCV's detector, but
# it needs a native lib (zbar). Fall back to OpenCV if it isn't installed.
try:
    from pyzbar import pyzbar  # type: ignore

    _HAVE_PYZBAR = True
except Exception:
    _HAVE_PYZBAR = False


class QrProbe:
    """Wraps whichever QR backend is available behind one detect() call."""

    def __init__(self) -> None:
        self.backend = "pyzbar" if _HAVE_PYZBAR else "opencv"
        self._cv = None if _HAVE_PYZBAR else cv2.QRCodeDetector()

    def detect(self, img):
        """Return (payload_or_None, points_or_None, seen_but_undecoded).

        payload: decoded text, or None if not decodable.
        points:  Nx2 int array of the QR corners to outline (if located).
        seen:    True if a finder pattern was located but not decoded.
        """
        if self.backend == "pyzbar":
            results = pyzbar.decode(img)
            if results:
                r = results[0]
                pts = np.array([(p.x, p.y) for p in r.polygon], dtype=np.int32)
                return r.data.decode("utf-8", errors="replace"), pts, False
            # pyzbar gives no "seen but undecoded" signal; report plain miss.
            return None, None, False

        # OpenCV: detectAndDecode tells us decode + location separately, so we
        # can distinguish "located but unreadable" from "nothing there".
        data, points, _ = self._cv.detectAndDecode(img)
        if points is not None:
            pts = points.reshape(-1, 2).astype(np.int32)
            if data:
                return data, pts, False
            return None, pts, True
        return None, None, False


def main() -> None:
    ap = argparse.ArgumentParser(description="SentinelEdge USB camera debug viewer + QR probe")
    ap.add_argument("--port", required=True, help="Serial port, e.g. COM5 or /dev/ttyACM0")
    ap.add_argument("--baud", type=int, default=115200, help="ignored for USB CDC, but pyserial needs it")
    ap.add_argument("--gray", action="store_true", help="start in grayscale view (what quirc sees)")
    ap.add_argument("--save-dir", default=".", help="directory for frames saved with 's' (default: cwd)")
    args = ap.parse_args()

    probe = QrProbe()
    ser = serial.Serial(args.port, args.baud, timeout=2)
    print(f"reading from {args.port} - QR backend: {probe.backend}")
    if probe.backend == "opencv":
        print("tip: `pip install pyzbar` for more robust decoding of weak frames")
    print("keys (in window): q quit | g grayscale | s save frame")

    frames = 0
    decodes = 0
    last_payload = None
    show_gray = args.gray

    while True:
        line = ser.readline()
        if not line:
            continue
        if not line.startswith(b"FRAME "):
            # Device log line -- includes the firmware's own quirc diagnostics.
            sys.stdout.write(line.decode("utf-8", errors="replace"))
            sys.stdout.flush()
            continue
        try:
            jpg = base64.b64decode(line[6:].strip())
            img = cv2.imdecode(np.frombuffer(jpg, dtype=np.uint8), cv2.IMREAD_COLOR)
        except Exception:
            continue
        if img is None:
            continue
        frames += 1

        payload, points, seen = probe.detect(img)
        if payload is not None:
            decodes += 1
            if payload != last_payload:
                # Print only on change so the console isn't flooded at frame rate.
                print(f"[decode] {payload}")
                last_payload = payload

        # Render. Optionally show the grayscale the scanner actually works on so
        # low-contrast / blown-out frames are obvious.
        view = cv2.cvtColor(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), cv2.COLOR_GRAY2BGR) if show_gray else img.copy()

        if points is not None and len(points) >= 4:
            color = (0, 255, 0) if payload is not None else (0, 200, 255)
            cv2.polylines(view, [points], True, color, 2, cv2.LINE_AA)

        if payload is not None:
            status, color = f"QR OK  {payload[:40]}", (0, 255, 0)
        elif seen:
            status, color = "QR SEEN (no decode)", (0, 200, 255)
        else:
            status, color = "NO QR", (0, 0, 255)

        cv2.putText(view, status, (6, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 1, cv2.LINE_AA)
        cv2.putText(view, f"frame {frames}  decoded {decodes}  {view.shape[1]}x{view.shape[0]}"
                    f"{'  [gray]' if show_gray else ''}",
                    (6, 38), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 255, 0), 1, cv2.LINE_AA)
        cv2.imshow("SentinelEdge camera (USB debug)", view)

        key = cv2.waitKey(1) & 0xFF
        if key == ord("q"):
            break
        if key == ord("g"):
            show_gray = not show_gray
        if key == ord("s"):
            path = f"{args.save_dir.rstrip('/')}/qrframe_{int(time.time())}_{frames}.png"
            cv2.imwrite(path, img)
            print(f"[saved] {path}")

    ser.close()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()

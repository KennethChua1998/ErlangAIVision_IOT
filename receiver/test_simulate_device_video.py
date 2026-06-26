"""Smoke test for simulate_device.py video-file mode.

Run: python test_simulate_device_video.py
"""

from __future__ import annotations

import argparse
from pathlib import Path
import tempfile

import cv2
import numpy as np

from simulate_device import H, W, Sim


CODECS = (("MJPG", ".avi"), ("XVID", ".avi"), ("mp4v", ".mp4"))


def make_video(directory: Path) -> Path:
    for codec, suffix in CODECS:
        path = directory / f"sim{suffix}"
        writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*codec), 5.0, (W, H))
        if not writer.isOpened():
            writer.release()
            continue
        try:
            for idx in range(4):
                frame = np.zeros((H, W, 3), dtype=np.uint8)
                frame[:] = (20 + idx * 20, 40, 70)
                cv2.putText(frame, f"frame {idx}", (40, H // 2), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2)
                writer.write(frame)
        finally:
            writer.release()
        if path.exists() and path.stat().st_size > 0:
            return path
    raise RuntimeError("could not create temporary test video with OpenCV")


def main() -> None:
    temp_parent = Path("C:/tmp") if Path("C:/tmp").exists() else None
    with tempfile.TemporaryDirectory(dir=temp_parent, ignore_cleanup_errors=True) as tmp:
        video = make_video(Path(tmp))
        args = argparse.Namespace(
            host="127.0.0.1",
            port=8765,
            fps=5,
            synthetic=False,
            video=str(video),
            loop_video=True,
            tone=True,
        )
        sim = Sim(args)
        try:
            first = sim.grab()
            second = sim.grab()
        finally:
            sim.close()
        assert first.startswith(b"\xff\xd8") and first.endswith(b"\xff\xd9")
        assert second.startswith(b"\xff\xd8") and second.endswith(b"\xff\xd9")
        assert first != second
    print("simulate_device video assertions passed")


if __name__ == "__main__":
    main()

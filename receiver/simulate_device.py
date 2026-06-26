"""Simulates the ESP32 device with the exact firmware wire protocol.

Lets the receiver and edge bridge be developed with zero hardware. Video can
come from a laptop webcam, a synthetic pannable scene, or a video file. Audio
comes from the laptop mic when available, or a 440 Hz tone. The simulator honors
pan/snapshot commands; in synthetic mode pan visibly shifts the scene.

Run the bridge first, then:
    python simulate_device.py --synthetic
    python simulate_device.py
    python simulate_device.py --video sample.mp4 --loop-video
"""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path
import time
from collections import deque

import cv2
import numpy as np
import websockets

try:
    import sounddevice as sd
except ImportError:  # pragma: no cover - optional local hardware dependency
    sd = None

FRAME_VIDEO, FRAME_AUDIO, FRAME_HEALTH, FRAME_SNAPSHOT = 1, 2, 3, 4
W, H = 400, 296  # matches firmware CIF contract (PROTOCOL.md)
SCENE_W = 1200  # synthetic scene is wider than the frame; pan crops a window
AUDIO_RATE = 16000
CHUNK = 320  # 20 ms


def millis() -> int:
    return int(time.monotonic() * 1000) & 0xFFFFFFFF


def pack(ftype: int, payload: bytes) -> bytes:
    return bytes([ftype]) + millis().to_bytes(4, "little") + payload


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="SentinelEdge ESP32 wire-protocol simulator")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--fps", type=float, default=25)
    ap.add_argument("--synthetic", action="store_true", help="synthetic scene instead of webcam")
    ap.add_argument("--video", default=None, help="video file to stream instead of webcam/synthetic")
    ap.add_argument("--loop-video", action="store_true", help="loop --video when it reaches EOF")
    ap.add_argument("--tone", action="store_true", help="440 Hz tone instead of mic")
    return ap


class Sim:
    def __init__(self, args: argparse.Namespace):
        self.args = args
        self.pan_target = 90
        self.pan = 90.0
        self.snap_pending = False
        self.fps_count = 0
        self.cap: cv2.VideoCapture | None = None
        self.video_path: Path | None = None

        if args.video:
            self.video_path = Path(args.video).expanduser().resolve()
            self.cap = cv2.VideoCapture(str(self.video_path))
            if not self.cap.isOpened():
                raise SystemExit(f"could not open video file: {self.video_path}")
            print(f"streaming video file: {self.video_path}")
        elif not args.synthetic:
            self.cap = cv2.VideoCapture(0)
            if not self.cap.isOpened():
                print("no webcam - falling back to synthetic scene")
                self.cap = None

        self.mic = deque()
        if sd is not None and not args.tone:
            try:
                self.stream = sd.InputStream(
                    samplerate=AUDIO_RATE,
                    channels=1,
                    dtype="int16",
                    blocksize=CHUNK,
                    callback=self._mic_cb,
                )
                self.stream.start()
            except Exception as exc:  # noqa: BLE001 - local demo fallback
                print(f"no mic ({exc}) - falling back to tone")
                self.stream = None
        else:
            self.stream = None
        self.tone_phase = 0

    def close(self) -> None:
        if self.cap is not None:
            self.cap.release()
            self.cap = None
        if self.stream is not None:
            self.stream.stop()
            self.stream.close()
            self.stream = None

    def _mic_cb(self, indata, _frames, _time, _status) -> None:
        self.mic.append(indata[:, 0].copy())
        if len(self.mic) > 50:
            self.mic.popleft()

    def tick_pan(self) -> None:
        # Mimic firmware slew: 2 deg / 20 ms.
        delta = self.pan_target - self.pan
        if abs(delta) > 0.1:
            self.pan += max(-2.0, min(2.0, delta))

    def grab(self) -> bytes:
        if self.video_path is not None:
            img = self._grab_video_file()
        elif self.cap is not None:
            ok, img = self.cap.read()
            if ok:
                img = cv2.resize(img, (W, H))
            else:
                img = np.zeros((H, W, 3), dtype=np.uint8)
        else:
            img = self._synthetic()

        cv2.putText(
            img,
            f"SIM pan={self.pan:.0f} {millis()}",
            (5, H - 8),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.4,
            (0, 200, 255),
            1,
        )
        ok, jpg = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), 70])
        return jpg.tobytes() if ok else b""

    def _grab_video_file(self) -> np.ndarray:
        assert self.cap is not None
        ok, img = self.cap.read()
        if not ok and self.args.loop_video:
            self.cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
            ok, img = self.cap.read()
        if not ok:
            img = np.zeros((H, W, 3), dtype=np.uint8)
            cv2.putText(img, "VIDEO EOF", (120, H // 2), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 255), 2)
        return cv2.resize(img, (W, H))

    def _synthetic(self) -> np.ndarray:
        t = time.monotonic()
        scene = np.zeros((H, SCENE_W, 3), dtype=np.uint8)
        scene[:] = (40, 30, 20)
        for x in range(0, SCENE_W, 80):
            cv2.line(scene, (x, 0), (x, H), (80, 80, 80), 1)
            cv2.putText(scene, str(x), (x + 4, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (120, 120, 120), 1)
        bx = int((np.sin(t * 0.7) * 0.5 + 0.5) * (SCENE_W - 60)) + 30
        by = int((np.sin(t * 1.9) * 0.5 + 0.5) * (H - 80)) + 40
        cv2.circle(scene, (bx, by), 25, (0, 165, 255), -1)
        x0 = int(self.pan / 180 * (SCENE_W - W))
        return scene[:, x0:x0 + W].copy()

    def audio_chunk(self) -> bytes:
        if self.mic:
            return self.mic.popleft().tobytes()
        if self.stream is not None:
            return np.zeros(CHUNK, dtype=np.int16).tobytes()  # mic warming up
        n = np.arange(self.tone_phase, self.tone_phase + CHUNK)
        self.tone_phase += CHUNK
        tone = (np.sin(2 * np.pi * 440 * n / AUDIO_RATE) * 3000).astype(np.int16)
        return tone.tobytes()


async def video_task(ws, sim: Sim) -> None:
    period = 1.0 / sim.args.fps if sim.args.fps > 0 else 0.04
    while True:
        sim.tick_pan()
        jpg = sim.grab()
        if jpg:
            ftype = FRAME_VIDEO
            if sim.snap_pending:
                ftype = FRAME_SNAPSHOT
                sim.snap_pending = False
            await ws.send(pack(ftype, jpg))
            sim.fps_count += 1
        await asyncio.sleep(period)


async def audio_task(ws, sim: Sim) -> None:
    while True:
        await ws.send(pack(FRAME_AUDIO, sim.audio_chunk()))
        await asyncio.sleep(CHUNK / AUDIO_RATE)


async def health_task(ws, sim: Sim) -> None:
    while True:
        fps = sim.fps_count
        sim.fps_count = 0
        health = {
            "rssi": -50,
            "fps": fps,
            "uptime": int(time.monotonic()),
            "pan": int(sim.pan),
            "heap": 200000,
            "psram": 8000000,
            "cam": 1,
            "mic": 1,
            "sim": 1,
        }
        await ws.send(pack(FRAME_HEALTH, json.dumps(health).encode()))
        await asyncio.sleep(1)


async def rx_task(ws, sim: Sim) -> None:
    async for msg in ws:
        if not isinstance(msg, str):
            continue
        try:
            cmd = json.loads(msg)
        except json.JSONDecodeError:
            continue
        if cmd.get("cmd") == "pan":
            sim.pan_target = max(0, min(180, int(cmd.get("angle", 90))))
            print(f"pan -> {sim.pan_target}")
        elif cmd.get("cmd") == "pan_delta":
            sim.pan_target = max(0, min(180, sim.pan_target + int(cmd.get("delta", 0))))
            print(f"pan -> {sim.pan_target}")
        elif cmd.get("cmd") == "snapshot":
            sim.snap_pending = True
            print("snapshot requested")


async def main(argv: list[str] | None = None) -> None:
    args = build_parser().parse_args(argv)
    sim = Sim(args)
    uri = f"ws://{args.host}:{args.port}/"
    try:
        while True:  # firmware-style reconnect loop
            try:
                async with websockets.connect(uri, max_size=None) as ws:
                    print(f"connected to {uri}")
                    await asyncio.gather(video_task(ws, sim), audio_task(ws, sim), health_task(ws, sim), rx_task(ws, sim))
            except (OSError, websockets.WebSocketException) as exc:
                print(f"disconnected ({exc}) - retrying in 1s")
                await asyncio.sleep(1)
    finally:
        sim.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass

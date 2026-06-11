"""Owns the device WebSocket: parses uplink frames, sends commands. No UI, no policy."""

import asyncio
import json
import time
from collections import deque

import websockets

FRAME_VIDEO, FRAME_AUDIO, FRAME_HEALTH, FRAME_SNAPSHOT = 1, 2, 3, 4
HEADER_LEN = 5


def now_ms():
    return time.monotonic() * 1000.0


class DeviceHub:
    def __init__(self):
        self.client = None
        self.latest = {"jpeg": None, "drift_ms": 0.0, "bytes": 0}
        self.health = None
        self.snapshot = None
        self.frame_times = deque(maxlen=200)
        self.audio_sink = None
        self.on_health = None
        self._ts_offset = None
        self._snapshot_evt = asyncio.Event()

    @property
    def connected(self):
        return self.client is not None

    async def handler(self, ws):
        if self.client is not None:
            await self.client.close()
        self.client = ws
        print(f"device connected: {ws.remote_address}")
        try:
            async for msg in ws:
                if isinstance(msg, str) or len(msg) < HEADER_LEN:
                    continue
                ftype = msg[0]
                dev_ts = int.from_bytes(msg[1:5], "little")
                payload = msg[HEADER_LEN:]
                t = now_ms()

                if ftype in (FRAME_VIDEO, FRAME_SNAPSHOT):
                    if self._ts_offset is None:
                        self._ts_offset = t - dev_ts
                    drift = (t - dev_ts) - self._ts_offset
                    if ftype == FRAME_SNAPSHOT:
                        self.snapshot = payload
                        self._snapshot_evt.set()
                    self.latest.update(jpeg=payload, drift_ms=drift, bytes=len(payload))
                    self.frame_times.append(t)
                elif ftype == FRAME_AUDIO:
                    if self.audio_sink:
                        self.audio_sink(payload)
                elif ftype == FRAME_HEALTH:
                    raw = payload.decode(errors="replace")
                    try:
                        self.health = json.loads(raw)
                    except ValueError:
                        pass
                    if self.on_health:
                        self.on_health(raw)
        except websockets.ConnectionClosed:
            pass
        finally:
            if self.client is ws:
                self.client = None
            print("device disconnected")

    async def send_cmd(self, cmd):
        if self.client is None:
            return False
        try:
            await self.client.send(json.dumps(cmd))
            return True
        except websockets.ConnectionClosed:
            return False

    async def request_snapshot(self, timeout=3.0):
        self._snapshot_evt.clear()
        if not await self.send_cmd({"cmd": "snapshot"}):
            return None
        try:
            await asyncio.wait_for(self._snapshot_evt.wait(), timeout)
        except asyncio.TimeoutError:
            return None
        return self.snapshot

    def fps_now(self):
        cutoff = now_ms() - 1000
        return sum(1 for t in self.frame_times if t > cutoff)

    def serve(self, port=8765):
        return websockets.serve(self.handler, "0.0.0.0", port, max_size=None)

"""Owns the device's USB-CDC serial link: parses uplink lines, sends commands.

A drop-in replacement for DeviceHub (device_hub.py) when the ESP32 is tethered
over USB instead of dialing in over WiFi. Same public surface the edge bridge
uses (latest / health / connected / on_health / fps_now / request_snapshot /
send_cmd / serve), so edge_bridge.py needs no other changes.

Wire format (see docs/USB_PIVOT_PLAN.md), one line per frame, "\\n"-terminated:
    V <base64-jpeg>   video frame
    S <base64-jpeg>   snapshot (in place of the next video frame after a snapshot cmd)
    H <json>          health (raw JSON, not base64)
    <anything else>   device log line -> printed, ignored by the parser

Downlink commands are JSON, one per line: {"cmd":"pan","angle":120}\\n etc.
"""

from __future__ import annotations

import asyncio
import base64
import json
import threading
import time
from collections import deque
from contextlib import asynccontextmanager

import serial  # pyserial


# A device is considered "connected" if we have seen any line from it within
# this window. The port being open is not enough -- nothing may be streaming.
CONNECTED_WINDOW_S = 3.0


def now_ms() -> float:
    return time.monotonic() * 1000.0


class SerialDeviceHub:
    def __init__(self, port: str, baud: int = 115200):
        self.port = port
        self.baud = baud
        self.latest = {"jpeg": None, "bytes": 0}
        self.health = None
        self.snapshot = None
        self.frame_times = deque(maxlen=200)
        self.on_health = None
        self._ser: serial.Serial | None = None
        self._buf = bytearray()
        self._last_rx = 0.0
        self._write_lock = threading.Lock()
        self._snapshot_evt = asyncio.Event()
        # frame-integrity counters (a truncated V/S line -> a partial JPEG, which
        # renders as a "cracked image"; we reject those and track how often)
        self._good = 0
        self._bad = 0
        self._last_log = 0.0

    @property
    def connected(self) -> bool:
        return self._last_rx > 0.0 and (time.monotonic() - self._last_rx) < CONNECTED_WINDOW_S

    @asynccontextmanager
    async def serve(self, _port_unused=None):
        """Open the serial port and run the reader for the lifetime of the block.

        The argument mirrors DeviceHub.serve(port); it is ignored here because the
        serial port comes from the constructor.
        """
        self._ser = serial.Serial(self.port, self.baud, timeout=0.1)
        # A full base64 video line is ~15-25 KB; the default OS RX buffer (often
        # 4 KB on Windows) overflows between reads and silently drops bytes,
        # truncating frames. Enlarge it where the platform supports it.
        try:
            self._ser.set_buffer_size(rx_size=1 << 20)
        except (AttributeError, OSError, ValueError):
            pass
        reader = asyncio.create_task(self._read_loop())
        try:
            yield self
        finally:
            reader.cancel()
            try:
                await reader
            except asyncio.CancelledError:
                pass
            if self._ser is not None:
                self._ser.close()
                self._ser = None

    async def _read_loop(self) -> None:
        while True:
            chunk = await asyncio.to_thread(self._blocking_read)
            if not chunk:
                continue
            self._buf.extend(chunk)
            while b"\n" in self._buf:
                line, _, rest = self._buf.partition(b"\n")
                self._buf = bytearray(rest)
                self._handle_line(bytes(line))

    def _blocking_read(self) -> bytes:
        # read(1) blocks up to the port timeout; once a byte lands, drain whatever
        # else is already buffered. Keeps latency low without busy-spinning.
        ser = self._ser
        if ser is None:
            return b""
        first = ser.read(1)
        if not first:
            return b""
        extra = ser.read(ser.in_waiting) if ser.in_waiting else b""
        return first + extra

    def _handle_line(self, line: bytes) -> None:
        if not line:
            return
        self._last_rx = time.monotonic()
        if line.startswith(b"V ") or line.startswith(b"S "):
            try:
                jpeg = base64.b64decode(line[2:].strip(), validate=False)
            except Exception:
                jpeg = b""
            # Only accept a complete JPEG (SOI ff d8 ... EOI ff d9). A truncated
            # line -> partial JPEG -> "cracked" frame in the browser; drop it and
            # keep showing the last good frame instead.
            if len(jpeg) >= 4 and jpeg[:2] == b"\xff\xd8" and jpeg[-2:] == b"\xff\xd9":
                self.latest.update(jpeg=jpeg, bytes=len(jpeg))
                self.frame_times.append(now_ms())
                self._good += 1
                if line.startswith(b"S "):
                    self.snapshot = jpeg
                    self._snapshot_evt.set()
            else:
                self._bad += 1
            self._maybe_log_integrity(len(line), len(jpeg))
        elif line.startswith(b"H "):
            raw = line[2:].decode("utf-8", errors="replace")
            try:
                self.health = json.loads(raw)
            except ValueError:
                return
            if self.on_health:
                self.on_health(raw)
        else:
            # Device log line (firmware Serial.print). Surface it like receive.py.
            text = line.decode("utf-8", errors="replace").rstrip()
            if text:
                print(f"[device] {text}")

    async def send_cmd(self, cmd: dict) -> bool:
        if self._ser is None:
            return False
        data = (json.dumps(cmd) + "\n").encode("utf-8")
        try:
            await asyncio.to_thread(self._write, data)
            return True
        except serial.SerialException:
            return False

    def _write(self, data: bytes) -> None:
        with self._write_lock:
            if self._ser is not None:
                self._ser.write(data)

    async def request_snapshot(self, timeout: float = 3.0):
        self._snapshot_evt.clear()
        if not await self.send_cmd({"cmd": "snapshot"}):
            return None
        try:
            await asyncio.wait_for(self._snapshot_evt.wait(), timeout)
        except asyncio.TimeoutError:
            return None
        return self.snapshot

    def _maybe_log_integrity(self, line_len: int, jpeg_len: int) -> None:
        now = time.monotonic()
        if now - self._last_log < 2.0:
            return
        self._last_log = now
        total = self._good + self._bad
        pct = (100.0 * self._bad / total) if total else 0.0
        print(
            f"[serial] frames good={self._good} bad={self._bad} ({pct:.0f}% dropped) "
            f"fps={self.fps_now()} last_line={line_len}B last_jpeg={jpeg_len}B"
        )

    def fps_now(self) -> int:
        cutoff = now_ms() - 1000
        return sum(1 for t in self.frame_times if t > cutoff)

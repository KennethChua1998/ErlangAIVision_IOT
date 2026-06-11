"""Receiver/test harness for the SentinelEdge device tier.

WS server the ESP32 (or simulate_device.py) pushes to. Shows video with
fps/latency overlay, plays audio, prints health. Keys: a/d pan, s snapshot, q quit.
"""

import argparse
import asyncio
import json
import queue
import threading
import time
from collections import deque

import cv2
import numpy as np
import sounddevice as sd
import websockets

FRAME_VIDEO, FRAME_AUDIO, FRAME_HEALTH, FRAME_SNAPSHOT = 1, 2, 3, 4
HEADER_LEN = 5
WINDOW = "SentinelEdge"

latest = {"jpeg": None, "drift_ms": 0.0, "bytes": 0}
snapshot_jpeg = None
cmd_q = queue.Queue()
audio_chunks = deque()
frame_times = deque(maxlen=200)
ts_offset = None
client = None


def now_ms():
    return time.monotonic() * 1000.0


def audio_callback(outdata, frames, _time, _status):
    out = np.zeros(frames, dtype=np.int16)
    pos = 0
    while pos < frames and audio_chunks:
        chunk = audio_chunks[0]
        n = min(len(chunk), frames - pos)
        out[pos:pos + n] = chunk[:n]
        if n < len(chunk):
            audio_chunks[0] = chunk[n:]
        else:
            audio_chunks.popleft()
        pos += n
    outdata[:, 0] = out


async def handler(ws):
    global client, ts_offset, snapshot_jpeg
    if client is not None:
        await client.close()
    client = ws
    print(f"device connected: {ws.remote_address}")
    try:
        async for msg in ws:
            if isinstance(msg, str):
                continue
            if len(msg) < HEADER_LEN:
                continue
            ftype = msg[0]
            dev_ts = int.from_bytes(msg[1:5], "little")
            payload = msg[HEADER_LEN:]
            t = now_ms()

            if ftype in (FRAME_VIDEO, FRAME_SNAPSHOT):
                if ts_offset is None:
                    ts_offset = t - dev_ts
                drift = (t - dev_ts) - ts_offset
                if ftype == FRAME_SNAPSHOT:
                    snapshot_jpeg = payload
                latest.update(jpeg=payload, drift_ms=drift, bytes=len(payload))
                frame_times.append(t)
            elif ftype == FRAME_AUDIO:
                audio_chunks.append(np.frombuffer(payload, dtype=np.int16))
                # >0.5 s backlog: drop to keep latency bounded
                if len(audio_chunks) > 25:
                    while len(audio_chunks) > 5:
                        audio_chunks.popleft()
            elif ftype == FRAME_HEALTH:
                print("health:", payload.decode(errors="replace"))
    except websockets.ConnectionClosed:
        pass
    finally:
        if client is ws:
            client = None
        print("device disconnected")


async def send_cmd(cmd):
    if client is not None:
        try:
            await client.send(json.dumps(cmd))
        except websockets.ConnectionClosed:
            pass


def fps_now():
    cutoff = now_ms() - 1000
    return sum(1 for t in frame_times if t > cutoff)


def stdin_reader():
    while True:
        try:
            cmd_q.put(input().strip().lower())
        except EOFError:
            return


async def ui_loop():
    global snapshot_jpeg
    pan = 90
    while True:
        if latest["jpeg"] is not None:
            img = cv2.imdecode(np.frombuffer(latest["jpeg"], np.uint8), cv2.IMREAD_COLOR)
            if img is not None:
                text = f"{fps_now()} fps  {latest['bytes'] / 1024:.1f} kB  d{latest['drift_ms']:+.0f} ms  pan {pan}"
                cv2.putText(img, text, (5, 15), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 255, 0), 1)
                cv2.imshow(WINDOW, img)
        else:
            status = np.zeros((240, 320, 3), dtype=np.uint8)
            if client is not None:
                cv2.putText(status, "device connected (no video)", (25, 110),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 1)
            else:
                cv2.putText(status, "waiting for device...", (40, 110),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.5, (200, 200, 200), 1)
            cv2.putText(status, f"pan target: {pan}   a/d=pan s=snap q=quit", (15, 140),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.4, (150, 150, 150), 1)
            cv2.imshow(WINDOW, status)

        if snapshot_jpeg is not None:
            name = f"snapshot_{int(time.time())}.jpg"
            with open(name, "wb") as f:
                f.write(snapshot_jpeg)
            print("saved", name)
            snapshot_jpeg = None

        # commands from the video window (keys) or the terminal (typed lines)
        key = cv2.waitKey(1) & 0xFF
        cmd = None
        if key == ord("q"):
            return
        if key in (ord("a"), ord("d"), ord("s")):
            cmd = chr(key)
        while not cmd_q.empty():
            cmd = cmd_q.get()
        if cmd in ("q", "quit"):
            return
        if cmd is not None:
            tail = "" if client else "   <- NO DEVICE CONNECTED, not sent"
            if cmd in ("a", "d"):
                pan = max(0, min(180, pan + (10 if cmd == "d" else -10)))
                print(f"cmd: pan -> {pan}{tail}")
                await send_cmd({"cmd": "pan", "angle": pan})
            elif cmd.startswith("pan"):
                try:
                    pan = max(0, min(180, int(cmd.split()[1])))
                    print(f"cmd: pan -> {pan}{tail}")
                    await send_cmd({"cmd": "pan", "angle": pan})
                except (IndexError, ValueError):
                    print("usage: pan <0-180>")
            elif cmd in ("s", "snap", "snapshot"):
                print(f"cmd: snapshot{tail}")
                await send_cmd({"cmd": "snapshot"})
            elif cmd:
                print("commands: pan <0-180> | a | d | s | q")

        await asyncio.sleep(0.005)


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    args = ap.parse_args()

    try:
        stream = sd.OutputStream(samplerate=16000, channels=1, dtype="int16",
                                 callback=audio_callback)
        stream.start()
    except Exception as e:
        stream = None
        print(f"audio output unavailable ({e}) - video only")

    threading.Thread(target=stdin_reader, daemon=True).start()

    async with websockets.serve(handler, "0.0.0.0", args.port, max_size=None):
        print(f"listening on ws://0.0.0.0:{args.port}")
        print("type commands here: pan <0-180> | a | d | s | q  (Enter to send)")
        await ui_loop()

    if stream:
        stream.stop()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    asyncio.run(main())

"""Interactive receiver/test harness for the SentinelEdge device tier.

Shows video with fps/latency overlay, plays audio, prints health.
Keys: a/d pan, w/s tilt, x snapshot, q quit (video window or terminal).
"""

import argparse
import asyncio
import queue
import threading
import time
from collections import deque

import cv2
import numpy as np
import sounddevice as sd

from device_hub import DeviceHub

WINDOW = "SentinelEdge"
TILT_MIN = 0
TILT_MAX = 180

hub = DeviceHub()
cmd_q = queue.Queue()
audio_chunks = deque()


def on_audio(payload):
    audio_chunks.append(np.frombuffer(payload, dtype=np.int16))
    # >0.5 s backlog: drop to keep latency bounded
    if len(audio_chunks) > 25:
        while len(audio_chunks) > 5:
            audio_chunks.popleft()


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


def stdin_reader():
    while True:
        try:
            cmd_q.put(input().strip().lower())
        except EOFError:
            return


async def ui_loop():
    pan = 90
    tilt = 90
    while True:
        if hub.latest["jpeg"] is not None:
            img = cv2.imdecode(np.frombuffer(hub.latest["jpeg"], np.uint8), cv2.IMREAD_COLOR)
            if img is not None:
                text = (f"{hub.fps_now()} fps  {hub.latest['bytes'] / 1024:.1f} kB  "
                        f"d{hub.latest['drift_ms']:+.0f} ms  pan {pan} tilt {tilt}")
                cv2.putText(img, text, (5, 15), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 255, 0), 1)
                cv2.imshow(WINDOW, img)
        else:
            status = np.zeros((240, 320, 3), dtype=np.uint8)
            if hub.connected:
                cv2.putText(status, "device connected (no video)", (25, 110),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 1)
            else:
                cv2.putText(status, "waiting for device...", (40, 110),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.5, (200, 200, 200), 1)
            cv2.putText(status, f"pan {pan} tilt {tilt}   a/d=pan w/s=tilt x=snap q=quit", (15, 140),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.4, (150, 150, 150), 1)
            cv2.imshow(WINDOW, status)

        if hub.snapshot is not None:
            name = f"snapshot_{int(time.time())}.jpg"
            with open(name, "wb") as f:
                f.write(hub.snapshot)
            print("saved", name)
            hub.snapshot = None

        # commands from the video window (keys) or the terminal (typed lines)
        key = cv2.waitKey(1) & 0xFF
        cmd = None
        if key == ord("q"):
            return
        if key in (ord("a"), ord("d"), ord("w"), ord("s"), ord("x")):
            cmd = chr(key)
        while not cmd_q.empty():
            cmd = cmd_q.get()
        if cmd in ("q", "quit"):
            return
        if cmd is not None:
            tail = "" if hub.connected else "   <- NO DEVICE CONNECTED, not sent"
            if cmd in ("a", "d"):
                pan = max(0, min(180, pan + (10 if cmd == "d" else -10)))
                print(f"cmd: pan -> {pan}{tail}")
                await hub.send_cmd({"cmd": "pan", "angle": pan})
            elif cmd in ("w", "s"):
                tilt = max(TILT_MIN, min(TILT_MAX, tilt + (10 if cmd == "w" else -10)))
                print(f"cmd: tilt -> {tilt}{tail}")
                await hub.send_cmd({"cmd": "tilt", "angle": tilt})
            elif cmd.startswith("pan"):
                try:
                    pan = max(0, min(180, int(cmd.split()[1])))
                    print(f"cmd: pan -> {pan}{tail}")
                    await hub.send_cmd({"cmd": "pan", "angle": pan})
                except (IndexError, ValueError):
                    print("usage: pan <0-180>")
            elif cmd.startswith("tilt"):
                try:
                    tilt = max(TILT_MIN, min(TILT_MAX, int(cmd.split()[1])))
                    print(f"cmd: tilt -> {tilt}{tail}")
                    await hub.send_cmd({"cmd": "tilt", "angle": tilt})
                except (IndexError, ValueError):
                    print(f"usage: tilt <{TILT_MIN}-{TILT_MAX}>")
            elif cmd == "x" or cmd in ("snap", "snapshot"):
                print(f"cmd: snapshot{tail}")
                await hub.send_cmd({"cmd": "snapshot"})
            elif cmd:
                print("commands: pan <0-180> | tilt <45-135> | a | d | w | s | x | q")

        await asyncio.sleep(0.005)


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    args = ap.parse_args()

    hub.audio_sink = on_audio
    hub.on_health = lambda raw: print("health:", raw)

    try:
        stream = sd.OutputStream(samplerate=16000, channels=1, dtype="int16",
                                 callback=audio_callback)
        stream.start()
    except Exception as e:
        stream = None
        print(f"audio output unavailable ({e}) - video only")

    threading.Thread(target=stdin_reader, daemon=True).start()

    async with hub.serve(args.port):
        print(f"listening on ws://0.0.0.0:{args.port}")
        print("type commands here: pan <0-180> | tilt <45-135> | a | d | w | s | x | q  (Enter to send)")
        await ui_loop()

    if stream:
        stream.stop()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    asyncio.run(main())

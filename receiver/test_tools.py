"""Loopback test: fake device on a real socket, exercised through the LLM tools.

Run: python test_tools.py
"""

import asyncio
import json

import websockets

from llm_tools import call_tool, get_health, get_live_snapshot, hub, pan_camera

PORT = 8799
JPEG = b"\xff\xd8fakejpeg\xff\xd9"


def frame(ftype, payload, ts=1000):
    return bytes([ftype]) + ts.to_bytes(4, "little") + payload


async def fake_device():
    async with websockets.connect(f"ws://127.0.0.1:{PORT}/") as ws:
        await ws.send(frame(3, json.dumps({"rssi": -50, "pan": 90}).encode()))
        async for msg in ws:
            cmd = json.loads(msg)
            if cmd["cmd"] == "snapshot":
                await ws.send(frame(4, JPEG))
            elif cmd["cmd"] == "pan":
                await ws.send(frame(3, json.dumps({"rssi": -50, "pan": cmd["angle"]}).encode()))


async def main():
    assert (await get_health()) == {"connected": False, "fps_received": 0}
    assert not (await pan_camera("absolute", 90))["ok"]

    async with hub.serve(PORT):
        dev = asyncio.create_task(fake_device())
        await asyncio.sleep(0.3)

        h = await get_health()
        assert h["connected"] and h["pan"] == 90, h

        r = await pan_camera("absolute", 200)          # clamps to 180
        assert r["ok"] and r["pan_before"] == 90, r
        r = await pan_camera("absolute", 90)           # inside the 5 s window
        assert not r["ok"] and "rate" in r["error"], r
        r = await pan_camera("sideways", 10)
        assert not r["ok"] and "mode" in r["error"], r

        assert await get_live_snapshot() == JPEG
        r = await call_tool("get_live_snapshot", {})   # inside the 2 s window
        assert not r["ok"] and "rate" in r["error"], r
        r = await call_tool("nope", {})
        assert not r["ok"], r

        await asyncio.sleep(0.2)
        assert hub.health["pan"] == 180, hub.health    # pan echoed back by fake device

        dev.cancel()
    print("all assertions passed")


if __name__ == "__main__":
    asyncio.run(main())

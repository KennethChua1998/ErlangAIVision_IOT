"""Device controls as LLM tools, with the relay-side guardrails the firmware deliberately omits.

Two ways to consume:
- MCP server (stdio):  python llm_tools.py [--ws-port 8765]
- Your own agent loop: import hub + TOOL_SCHEMAS + call_tool (OpenAI-style, works with Qwen/Ollama)
"""

import base64
import time

from device_hub import DeviceHub

hub = DeviceHub()

PAN_MIN_INTERVAL_S = 5.0
SNAPSHOT_MIN_INTERVAL_S = 2.0
_last_call = {}


def _rate_gate(kind, interval):
    now = time.monotonic()
    wait = _last_call.get(kind, -interval) + interval - now
    if wait > 0:
        return round(wait, 1)
    _last_call[kind] = now
    return 0


async def pan_camera(mode: str, angle_deg: float) -> dict:
    """Pan the camera to bring a subject into frame. Fire-and-forget: the servo slews
    ~100 deg/s, so wait ~1.5 s then call get_live_snapshot or get_health to re-check."""
    if not hub.connected:
        return {"ok": False, "error": "device not connected"}
    if mode not in ("absolute", "relative"):
        return {"ok": False, "error": "mode must be 'absolute' or 'relative'"}
    wait = _rate_gate("pan", PAN_MIN_INTERVAL_S)
    if wait:
        return {"ok": False, "error": f"rate limited, retry in {wait}s"}
    if mode == "absolute":
        sent = await hub.send_cmd({"cmd": "pan", "angle": max(0, min(180, round(angle_deg)))})
    else:
        sent = await hub.send_cmd({"cmd": "pan_delta", "delta": round(angle_deg)})
    return {"ok": sent, "pan_before": (hub.health or {}).get("pan")}


async def get_live_snapshot() -> bytes:
    """Fresh JPEG from the camera (arrives in place of the next video frame)."""
    if not hub.connected:
        raise RuntimeError("device not connected")
    wait = _rate_gate("snapshot", SNAPSHOT_MIN_INTERVAL_S)
    if wait:
        raise RuntimeError(f"rate limited, retry in {wait}s")
    jpeg = await hub.request_snapshot()
    if jpeg is None:
        raise RuntimeError("device did not answer within 3 s")
    return jpeg


async def get_health() -> dict:
    """Last device heartbeat (rssi, fps, uptime, pan, heap...) plus connection state."""
    return {"connected": hub.connected, "fps_received": hub.fps_now(), **(hub.health or {})}


TOOL_SCHEMAS = [
    {"type": "function", "function": {
        "name": "pan_camera",
        "description": "Pan the camera to bring a subject into frame. Servo slews ~100 deg/s; "
                       "wait ~1.5 s then call get_live_snapshot to re-check.",
        "parameters": {
            "type": "object",
            "properties": {
                "mode": {"type": "string", "enum": ["absolute", "relative"]},
                "angle_deg": {"type": "number", "description": "0-180 if absolute, +/- degrees if relative"},
            },
            "required": ["mode", "angle_deg"],
        },
    }},
    {"type": "function", "function": {
        "name": "get_live_snapshot",
        "description": "Take a fresh JPEG snapshot from the camera. Returns base64 JPEG.",
        "parameters": {"type": "object", "properties": {}},
    }},
    {"type": "function", "function": {
        "name": "get_health",
        "description": "Device heartbeat: connection state, received fps, rssi, current pan angle, uptime.",
        "parameters": {"type": "object", "properties": {}},
    }},
]


async def call_tool(name: str, args: dict) -> dict:
    try:
        if name == "pan_camera":
            return await pan_camera(**args)
        if name == "get_live_snapshot":
            return {"ok": True, "jpeg_base64": base64.b64encode(await get_live_snapshot()).decode()}
        if name == "get_health":
            return await get_health()
    except (RuntimeError, TypeError) as e:
        return {"ok": False, "error": str(e)}
    return {"ok": False, "error": f"unknown tool '{name}'"}


def main():
    import argparse
    from contextlib import asynccontextmanager

    from mcp.server.fastmcp import FastMCP, Image

    ap = argparse.ArgumentParser()
    ap.add_argument("--ws-port", type=int, default=8765, help="port the device dials into")
    args = ap.parse_args()

    @asynccontextmanager
    async def lifespan(_server):
        async with hub.serve(args.ws_port):
            yield {}

    mcp = FastMCP("sentineledge-device", lifespan=lifespan)

    mcp.tool(name="pan_camera")(pan_camera)
    mcp.tool(name="get_health")(get_health)

    @mcp.tool(name="get_live_snapshot")
    async def _snapshot_tool() -> Image:
        """Take a fresh JPEG snapshot from the camera."""
        return Image(data=await get_live_snapshot(), format="jpeg")

    mcp.run()


if __name__ == "__main__":
    main()

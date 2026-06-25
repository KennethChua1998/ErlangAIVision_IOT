"""Unit and loopback checks for the backend edge bridge.

Run: python test_edge_bridge.py
"""

import asyncio
import json

import websockets

from edge_bridge import (
    BridgeConfig,
    EdgeBridge,
    command_result,
    command_to_device_command,
    health_to_heartbeat,
)


PORT = 8801
JPEG = b"\xff\xd8bridgejpeg\xff\xd9"


def frame(ftype, payload, ts=1000):
    return bytes([ftype]) + ts.to_bytes(4, "little") + payload


def test_translation_helpers():
    heartbeat = health_to_heartbeat(
        {"rssi": -55, "fps": 24, "pan": 181, "tilt": "45"},
        connected=True,
    )
    assert heartbeat == {
        "health_status": "online",
        "rssi": -55.0,
        "fps": 24.0,
        "current_pan": 180,
        "current_tilt": 45,
    }
    assert health_to_heartbeat(None, connected=False)["health_status"] == "offline"

    assert command_to_device_command(
        {"type": "command.pan_camera", "payload": {"angle": -10}}
    ) == {"cmd": "pan", "angle": 0}
    assert command_to_device_command(
        {"type": "command.tilt_camera", "payload": {"angle": 120}}
    ) == {"cmd": "tilt", "angle": 120}
    assert command_to_device_command({"type": "command.get_live_snapshot"}) == {"cmd": "snapshot"}
    assert command_to_device_command({"type": "event.created"}) is None

    result = command_result("cmd_1", "ok", {"angle": 90})
    assert result["type"] == "response.command_result"
    assert result["request_id"] == "cmd_1"
    assert result["payload"]["angle"] == 90


async def fake_device(received):
    async with websockets.connect(f"ws://127.0.0.1:{PORT}/") as ws:
        await ws.send(frame(3, json.dumps({"rssi": -50, "fps": 12, "pan": 90, "tilt": 90}).encode()))
        async for msg in ws:
            cmd = json.loads(msg)
            received.append(cmd)
            if cmd["cmd"] == "snapshot":
                await ws.send(frame(4, JPEG))
            elif cmd["cmd"] in ("pan", "tilt"):
                await ws.send(
                    frame(
                        3,
                        json.dumps(
                            {
                                "rssi": -49,
                                "fps": 12,
                                "pan": cmd.get("angle", 90),
                                "tilt": cmd.get("angle", 90),
                            }
                        ).encode(),
                    )
                )


async def test_bridge_device_relay():
    received = []
    config = BridgeConfig(
        api_base_url="http://localhost:8000",
        edge_token="test-token",
        device_port=PORT,
        snapshot_timeout_s=1.0,
    )
    bridge = EdgeBridge(config)

    async with bridge.hub.serve(PORT):
        device_task = asyncio.create_task(fake_device(received))
        await asyncio.sleep(0.2)

        pan_result = await bridge._handle_backend_command(
            {"type": "command.pan_camera", "request_id": "cmd_pan", "payload": {"angle": 45}}
        )
        assert pan_result["request_id"] == "cmd_pan"
        assert pan_result["status"] == "ok"
        assert pan_result["payload"] == {"angle": 45}

        snapshot_result = await bridge._handle_backend_command(
            {"type": "command.get_live_snapshot", "request_id": "cmd_snap", "payload": {}}
        )
        assert snapshot_result["request_id"] == "cmd_snap"
        assert snapshot_result["status"] == "ok"
        assert snapshot_result["payload"]["snapshot_bytes"] == len(JPEG)

        assert received[0] == {"cmd": "pan", "angle": 45}
        assert received[1] == {"cmd": "snapshot"}

        device_task.cancel()


async def test_qr_health_token_adoption():
    bridge = EdgeBridge(
        BridgeConfig(
            api_base_url="http://localhost:8000",
            device_port=PORT + 2,
        )
    )
    bridge._handle_device_health(json.dumps({"rssi": -47, "edge_token": "qr-token"}))
    await asyncio.wait_for(bridge._wait_for_edge_token(), timeout=0.1)
    assert bridge.config.edge_token == "qr-token"


async def test_disconnected_command_error():
    bridge = EdgeBridge(
        BridgeConfig(
            api_base_url="http://localhost:8000",
            edge_token="test-token",
            device_port=PORT + 1,
        )
    )
    result = await bridge._handle_backend_command(
        {"type": "command.pan_camera", "request_id": "cmd_missing", "payload": {"angle": 90}}
    )
    assert result["request_id"] == "cmd_missing"
    assert result["status"] == "error"
    assert result["payload"]["error"] == "device_not_connected"


async def main():
    test_translation_helpers()
    await test_bridge_device_relay()
    await test_disconnected_command_error()
    print("all edge bridge assertions passed")


if __name__ == "__main__":
    asyncio.run(main())

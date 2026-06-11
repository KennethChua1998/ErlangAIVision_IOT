# Device Wire Protocol

The ESP32 connects **out** to the receiver as a WebSocket client (`ws://<laptop>:8765/`). One socket carries everything. This document is the contract between the firmware and whatever consumes it (test harness today, the edge tier / command relay later).

## Uplink: device → receiver (binary frames)

Every binary message: `[1 byte type][4 bytes uint32 little-endian timestamp_ms][payload]`

The timestamp is the device's `millis()` — use it for inter-frame timing/latency drift, not wall-clock.

| Type | Name | Payload | Rate |
|---|---|---|---|
| `0x01` | video | JPEG image (QVGA 320×240) | ~25 fps (whatever the link sustains; stale frames are dropped, never queued) |
| `0x02` | audio | 640 bytes = 320 samples, int16 LE mono 16 kHz (20 ms) | 50/s |
| `0x03` | health | UTF-8 JSON (below) | 1/s |
| `0x04` | snapshot | JPEG image — sent once in response to a `snapshot` command, in place of the next video frame | on demand |

Health JSON fields:

```json
{"rssi": -55, "fps": 24, "uptime": 120, "pan": 90, "heap": 250000, "psram": 8000000, "cam": 1, "mic": 1}
```

`fps` = video frames actually sent in the last second. `pan` = current servo angle (degrees). `cam`/`mic` = 1 if that capture pipeline initialized. `uptime` in seconds.

## Downlink: receiver → device (text frames, JSON)

| Command | Effect |
|---|---|
| `{"cmd":"pan","angle":120}` | pan to an **absolute** angle. Clamped to 0–180. |
| `{"cmd":"pan_delta","delta":-15}` | pan **relative** to the current target. Clamped to 0–180. |
| `{"cmd":"snapshot"}` | next captured frame is sent as type `0x04` instead of `0x01`. |

Pan semantics:
- The servo does not jump: it slews at **2° per 20 ms** (≈100°/s), so a 90°→180° move takes ~0.9 s. Read progress from `pan` in the health frames.
- Commands are fire-and-forget; there is no per-command ack. Confirmation = observing `pan` converge in health.
- Rate limiting, max-pans-per-event, auto-home, and audit logging are **backend/relay responsibilities** (spec §6 guardrails) — the firmware deliberately stays dumb and obeys.

## Sending a command from your own code

Whoever holds the server side of the socket can command the device:

```python
import json
# inside your websockets handler, `ws` is the device's connection:
await ws.send(json.dumps({"cmd": "pan", "angle": 120}))
await ws.send(json.dumps({"cmd": "pan_delta", "delta": -15}))
await ws.send(json.dumps({"cmd": "snapshot"}))
```

Reference implementations: frame parsing in [receiver/receive.py](../receiver/receive.py) (`handler()`), command emission in the same file (`send_cmd()`), and a full device-side reference in [receiver/simulate_device.py](../receiver/simulate_device.py). Firmware truth: [firmware/src/protocol.h](../firmware/src/protocol.h) (framing) and `handleCommand()` in [firmware/src/net_ws.cpp](../firmware/src/net_ws.cpp) (commands).

## Versioning / extension

New uplink types = new type byte (receiver must ignore unknown types). New commands = new `"cmd"` value (firmware ignores unknown commands). If audio ever needs its own socket, move type `0x02` to port+1 — framing is self-describing, nothing else changes.

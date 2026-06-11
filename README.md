# SentinelEdge T1 — ESP32 Device Tier

Low-latency WebSocket push of OV2640 MJPEG video + INMP441 16 kHz PCM audio from an ESP32 to a laptop receiver. The ESP32 is the WebSocket **client**; the laptop runs the server. Pan-servo control, on-demand snapshots, and a 1 Hz health heartbeat ride the same socket.

## Where this fits

This repo is the device tier of [SentinelEdge](docs/SPEC.md) — a runtime-configurable surveillance system (Qwen Cloud Global AI Hackathon, Track 5):

```
ESP32 (T1) ──dials──▶ edge laptop (T2) ──dials──▶ cloud backend (T3) ◀── web/mobile app (T4)
  this repo            YOLO/YAMNet +               Qwen-Agent + MCP        agent CRUD,
                       local Qwen triage,          (qwen3-vl-plus),        live view,
                       command relay               OSS, alerts             pan buttons
```

The device is LAN-only and dials **one** outbound WebSocket to T2. Everything — video, audio, health up; pan/snapshot commands down — rides that socket. Pan commands can originate from the app (T4), from the cloud model's `pan_camera` MCP tool, or from T2 itself; all of them funnel through T2's relay onto the same socket, and the firmware neither knows nor cares who sent them. Guardrails (rate limits, max pans per event, manual-overrides-auto, audit log) are deliberately backend/relay responsibilities — the firmware stays dumb.

The full team spec is at [docs/SPEC.md](docs/SPEC.md). It still describes the device's original HTTP-pull API — what's actually built is the WebSocket protocol in [docs/PROTOCOL.md](docs/PROTOCOL.md), which is the contract to code against.

Supported boards (one codebase, pick at build time):

| env | board | notes |
|---|---|---|
| `xiao_s3` | **Seeed XIAO ESP32-S3 Sense (our board)** | camera + PDM mic onboard, zero wiring except the servo — default env |
| `wokwi` | Wokwi emulator (no hardware) | runs the real firmware in VS Code — see [docs/SIMULATION.md](docs/SIMULATION.md) |
| `nano_esp32` | Arduino Nano ESP32 (ABX00083) | fallback; camera hand-wired — see [docs/WIRING.md](docs/WIRING.md) |
| `esp32cam` | AI-Thinker ESP32-CAM | fallback; camera socketed, flash via USB-TTL (GPIO0→GND) |

## Quickstart

**1. Receiver (laptop):**

```
cd receiver
pip install -r requirements.txt
python receive.py
```

Shows the video window with fps/latency overlay, plays audio, prints health lines.
Control by typing in the terminal (`pan <0-180>` | `a`/`d` ±10° | `s` snapshot | `q` quit) or with the same keys in the video window.

**2. Firmware:**

```
cd firmware
copy src\secrets.h.example src\secrets.h   # then edit: WiFi creds + laptop IP
pio run -t upload                          # defaults to xiao_s3
```

**3. No hardware yet? Two options — see [docs/SIMULATION.md](docs/SIMULATION.md):**

- **Wokwi** (`pio run -e wokwi` + the Wokwi VS Code extension) — emulates the **real C++ firmware**: WiFi, protocol, health, pan commands moving a virtual servo.
- **Python device simulator** (`python receiver/simulate_device.py`) — same wire protocol with real video+audio from the laptop webcam/mic (or synthetic feeds), for developing the edge tier against actual media.

## LLM tools

[receiver/llm_tools.py](receiver/llm_tools.py) exposes the device to an agent as tools — `pan_camera` (absolute/relative), `get_live_snapshot`, `get_health` — with the relay-side guardrails the firmware deliberately omits (angle clamping, one pan per 5 s, one snapshot per 2 s).

```
python receiver/llm_tools.py        # MCP server on stdio (Claude, Qwen-Agent, ...)
```

Or skip MCP and import `TOOL_SCHEMAS` + `call_tool` for OpenAI-style function calling (Ollama/Qwen). Both paths and the interactive harness share the socket logic in [receiver/device_hub.py](receiver/device_hub.py). Loopback test: `python receiver/test_tools.py`.

## Wire protocol (one socket)

Uplink binary: `[1B type][4B uint32 LE timestamp_ms][payload]`
`0x01` JPEG frame · `0x02` PCM chunk (20 ms, 640 B, int16 mono 16 kHz) · `0x03` health JSON · `0x04` snapshot JPEG

Downlink text JSON: `{"cmd":"pan","angle":0-180}` · `{"cmd":"pan_delta","delta":±deg}` · `{"cmd":"snapshot"}`

Full contract (framing, health fields, pan semantics, code examples): [docs/PROTOCOL.md](docs/PROTOCOL.md)

Bring-up order, latency tuning, and failure modes: [docs/WIRING.md](docs/WIRING.md).

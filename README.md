# SentinelEdge T1 — ESP32 Device Tier

Firmware that streams live video and audio from an ESP32 camera board to a laptop over a single WebSocket, with low latency. The same socket carries pan-servo commands, on-demand snapshots, and a once-per-second health heartbeat. The ESP32 is the WebSocket client; the laptop is the server.

This repo is the device tier of **SentinelEdge**, a runtime-configurable surveillance system built for the Qwen Cloud Global AI Hackathon (Track 5). The full team spec is in [docs/SPEC.md](docs/SPEC.md).

## How it fits into the system

```
ESP32 (T1) ──dials──▶ edge laptop (T2) ──dials──▶ cloud backend (T3) ◀── web/mobile app (T4)
 this repo            YOLO/YAMNet +              Qwen-Agent + MCP        agent CRUD,
                      local Qwen triage,         (qwen3-vl-plus),        live view,
                      command relay              OSS, alerts             pan buttons
```

- The device stays on the LAN and opens **one** outbound WebSocket to the laptop. It is never exposed to the Internet.
- Pan commands may come from the mobile app, from the cloud model's `pan_camera` tool, or from the laptop itself. They all pass through the laptop's relay onto the same socket. The firmware does not know or care who sent a command.
- The firmware is deliberately simple: no rate limiting, no auth, no audit log. Those guardrails belong to the laptop relay and the backend.

Note: the spec still describes an older HTTP-based device API. The protocol actually implemented is the WebSocket contract in [docs/PROTOCOL.md](docs/PROTOCOL.md) — code against that.

## Supported boards

One codebase; pick a board at build time with `pio run -e <env>`.

| env | board | notes |
|---|---|---|
| `xiao_s3` | **Seeed XIAO ESP32-S3 Sense (our board)** | default env; camera and mic onboard, only the servo needs wiring |
| `wokwi` | Wokwi emulator | no hardware needed; see [docs/SIMULATION.md](docs/SIMULATION.md) |
| `nano_esp32` | Arduino Nano ESP32 | fallback; camera must be hand-wired, see [docs/WIRING.md](docs/WIRING.md) |
| `esp32cam` | AI-Thinker ESP32-CAM | fallback; flash via USB-TTL adapter (GPIO0 to GND) |

## Quickstart

**1. Start the receiver on the laptop:**

```
cd receiver
pip install -r requirements.txt
python receive.py
```

A video window opens with an fps/latency overlay; audio plays and health lines are printed.
Commands work from the terminal or the video window: `pan <0-180>`, `a`/`d` to pan ±10°, `s` for a snapshot, `q` to quit.

**2. Flash the firmware:**

```
cd firmware
copy src\secrets.h.example src\secrets.h   # then edit: WiFi credentials + laptop IP
pio run -t upload                          # defaults to xiao_s3
```

**3. No hardware yet?** Two options, both covered in [docs/SIMULATION.md](docs/SIMULATION.md):

- **Wokwi** (`pio run -e wokwi` plus the Wokwi VS Code extension) runs the real C++ firmware in an emulator: WiFi, the wire protocol, health frames, and pan commands moving a virtual servo.
- **Device simulator** (`python receiver/simulate_device.py`) speaks the same wire protocol but uses the laptop's webcam and mic, so the edge tier can be developed against real media.

## Controlling the camera from an LLM

[receiver/llm_tools.py](receiver/llm_tools.py) lets an AI agent operate the device through three tools: `pan_camera` (absolute or relative), `get_live_snapshot`, and `get_health`. This layer adds the guardrails the firmware leaves out: angle clamping, at most one pan per 5 seconds, and at most one snapshot per 2 seconds.

Run it as an MCP server (works with Claude, Qwen-Agent, or any MCP client):

```
python receiver/llm_tools.py
```

For OpenAI-style function calling (Ollama/Qwen) instead, import `TOOL_SCHEMAS` and `call_tool` from the same file. Both paths share the socket logic in [receiver/device_hub.py](receiver/device_hub.py), which is also what the interactive harness uses. A loopback self-test is available with `python receiver/test_tools.py`.

## Wire protocol

Everything rides one socket.

- **Uplink (binary):** `[1B type][4B uint32 LE timestamp_ms][payload]`
  Types: `0x01` JPEG frame · `0x02` PCM audio chunk (20 ms, 640 B, int16 mono 16 kHz) · `0x03` health JSON · `0x04` snapshot JPEG
- **Downlink (text JSON):** `{"cmd":"pan","angle":0-180}` · `{"cmd":"pan_delta","delta":±deg}` · `{"cmd":"snapshot"}`

The full contract (framing, health fields, pan semantics, code examples) is in [docs/PROTOCOL.md](docs/PROTOCOL.md).
Bring-up order, latency tuning, and failure modes are in [docs/WIRING.md](docs/WIRING.md).

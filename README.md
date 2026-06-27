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

**1. Flash the firmware:**

```
cd firmware
copy src\secrets.h.example src\secrets.h   # optional fallback (Wokwi / no-QR builds)
pio run -t upload                          # defaults to xiao_s3
```

**QR provisioning (no secrets.h editing for Wi-Fi):** on first boot with no
saved config the device enters **pairing mode** and scans the QR shown by the
app (**Cameras → Add camera**). The QR carries Wi-Fi SSID/password + the
receiver (laptop) IP + port `8765` + the camera edge token; the device saves it to NVS and reboots into
stream mode. Hold the **BOOT button at reset** to wipe the saved config and
re-pair. `secrets.h` remains the fallback when nothing is provisioned (and for
Wokwi, which has no camera). Provisioning pulls in `ArduinoJson` +
`ESP32QRCodeReader` and uses the `huge_app` partition (see `platformio.ini`).

**2. No hardware yet?** Two options:

- **Wokwi** (`pio run -e wokwi` plus the Wokwi VS Code extension) runs the real C++ firmware in an emulator: WiFi, the wire protocol, health frames, and pan commands moving a virtual servo. See [docs/SIMULATION.md](docs/SIMULATION.md).
- **Device simulator** — `simulate_device.py` speaks the same wire protocol from the laptop webcam, a synthetic scene, or a video clip. It lives in the **SentinelEdge_LaptopEdge** repo, next to the receiver it feeds.

## Receiving, controlling, and testing the stream

The receiver, bridge, command relay, MCP agent tools, and the device simulator all
live in the sibling **SentinelEdge_LaptopEdge** repo — the T2 edge tier. The ESP32
dials into it at `ws://<laptop-ip>:8765/`; pan, tilt, and snapshot commands ride
back down the same socket. The bridge also serves a local MJPEG preview on `:8766`
and forwards frames to the backend. See that repo for the receiver, the agent and
MCP tools, the no-hardware simulator loop, and the USB transport design.

## Wire protocol

Everything rides one socket.

- **Uplink (binary):** `[1B type][4B uint32 LE timestamp_ms][payload]`
  Types: `0x01` JPEG frame · `0x02` PCM audio chunk (20 ms, 640 B, int16 mono 16 kHz) · `0x03` health JSON · `0x04` snapshot JPEG
- **Downlink (text JSON):** `{"cmd":"pan","angle":0-180}` · `{"cmd":"pan_delta","delta":±deg}` · `{"cmd":"snapshot"}`

The full contract (framing, health fields, pan semantics, code examples) is in [docs/PROTOCOL.md](docs/PROTOCOL.md).
Bring-up order, latency tuning, and failure modes are in [docs/WIRING.md](docs/WIRING.md).



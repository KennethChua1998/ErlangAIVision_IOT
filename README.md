# SentinelEdge T1 — ESP32 Device Tier

Low-latency WebSocket push of OV2640 MJPEG video + INMP441 16 kHz PCM audio from an ESP32 to a laptop receiver. The ESP32 is the WebSocket **client**; the laptop runs the server. Pan-servo control, on-demand snapshots, and a 1 Hz health heartbeat ride the same socket.

Supported boards (one codebase, pick at build time):

| env | board | notes |
|---|---|---|
| `nano_esp32` | Arduino Nano ESP32 (ABX00083) | ESP32-S3, 8 MB PSRAM, camera hand-wired — see [docs/WIRING.md](docs/WIRING.md) |
| `esp32cam` | AI-Thinker ESP32-CAM | camera socketed, flash via USB-TTL (GPIO0→GND) |
| `xiao_s3` | Seeed XIAO ESP32-S3 Sense | camera + PDM mic onboard — least wiring of all |
| `wokwi` | Wokwi emulator (no hardware) | runs the real firmware in VS Code — see [docs/SIMULATION.md](docs/SIMULATION.md) |

## Quickstart

**1. Receiver (laptop):**

```
cd receiver
pip install -r requirements.txt
python receive.py
```

Shows the video window with fps/latency overlay, plays audio, prints health lines.
Keys: `a`/`d` pan ±10°, `s` snapshot to `snapshot_<ts>.jpg`, `q` quit.

**2. Firmware:**

```
cd firmware
copy src\secrets.h.example src\secrets.h   # then edit: WiFi creds + laptop IP
pio run -e nano_esp32 -t upload            # or -e esp32cam
```

**3. No hardware yet? Two options — see [docs/SIMULATION.md](docs/SIMULATION.md):**

- **Wokwi** (`pio run -e wokwi` + the Wokwi VS Code extension) — emulates the **real C++ firmware**: WiFi, protocol, health, pan commands moving a virtual servo.
- **Python device simulator** (`python receiver/simulate_device.py`) — same wire protocol with real video+audio from the laptop webcam/mic (or synthetic feeds), for developing the edge tier against actual media.

## Wire protocol (one socket)

Uplink binary: `[1B type][4B uint32 LE timestamp_ms][payload]`
`0x01` JPEG frame · `0x02` PCM chunk (20 ms, 640 B, int16 mono 16 kHz) · `0x03` health JSON · `0x04` snapshot JPEG

Downlink text JSON: `{"cmd":"pan","angle":0-180}` · `{"cmd":"snapshot"}`

Bring-up order, latency tuning, and failure modes: [docs/WIRING.md](docs/WIRING.md).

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

For backend-connected operation, run the headless bridge instead of the
interactive receiver:

```
cd receiver
set SENTINELEDGE_API_BASE_URL=http://localhost:8000
python edge_bridge.py
```

The bridge waits for your real ESP32 to dial in at `ws://<laptop-ip>:8765/`. If no
`SENTINELEDGE_EDGE_TOKEN` or `--edge-token` is provided, it adopts the token from the
app pairing QR after the camera connects. It sends device heartbeats to the FastAPI backend, pulls active agent configs, and relays
backend WebSocket commands (`pan`, `tilt`, `snapshot`) to the firmware. After the
bridge starts, power or reset the ESP32 with `WS_HOST` set to the laptop IP.

**2. Flash the firmware:**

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

## Testing the stream end to end

Two transports feed the same bridge: the WiFi WebSocket (default `xiao_s3` env,
device dials in on `:8765`) and USB-CDC serial (`usb_stream` env, device tethered
by USB). The bridge ([receiver/edge_bridge.py](receiver/edge_bridge.py)) serves a
local MJPEG preview on `:8766` and forwards frames to the backend, so you can test
at three levels. USB transport design: [docs/USB_PIVOT_PLAN.md](docs/USB_PIVOT_PLAN.md).

### 1. Receiver unit / loopback tests (no hardware)

```
cd receiver
python test_edge_bridge.py     # translation, device relay, and command paths
python test_tools.py           # llm_tools loopback
```

### 2. Bridge local preview on `:8766` (confirm frames before the cloud hop)

USB path (real device):

```
cd firmware && pio run -e usb_stream -t upload     # flash the USB-CDC stream build
cd ..\receiver
python edge_bridge.py --serial-port COM5           # use your board's COM port
```

No hardware (WiFi/WS path) — run the bridge as a WS server and feed it the laptop
webcam simulator (this exercises the bridge→backend path, not the USB hop):

```
python edge_bridge.py                              # WS server on :8765
python simulate_device.py --synthetic              # fake device, no webcam needed
```

Then, on the laptop, check:

- `http://localhost:8766/health` → `device_connected: true`, `has_frame: true`, `fps_received` > 0
- `http://localhost:8766/snapshot.jpg` → one clean frame
- `http://localhost:8766/video.mjpg` → live MJPEG

On the USB path the bridge logs a per-2s integrity line,
`[serial] frames good=… bad=… (…% dropped)`. A high `bad%` means truncated
base64 lines (a "cracked"/flickering image); shrink each line by lowering
`CAM_FRAME_INTERVAL_MS` or the frame size in [firmware/src/config.h](firmware/src/config.h).

### 3. Full chain to the backend + app

Point the bridge at the running backend with the device's edge token (shown in the
app's **Cameras → Add camera** dialog):

```
python edge_bridge.py --serial-port COM5 \
    --api-base-url http://localhost:8000 --edge-token se_edge_xxx
```

The backend fans the frames out to the Flutter live view. For the app/backend side,
see `SentinelEdge-Fullstack/README.md` → "Live Video". For a deployed backend, pass
the `https://…` URL instead — the bridge upgrades the relay sockets to `wss://`
automatically; no other change.

## Wire protocol

Everything rides one socket.

- **Uplink (binary):** `[1B type][4B uint32 LE timestamp_ms][payload]`
  Types: `0x01` JPEG frame · `0x02` PCM audio chunk (20 ms, 640 B, int16 mono 16 kHz) · `0x03` health JSON · `0x04` snapshot JPEG
- **Downlink (text JSON):** `{"cmd":"pan","angle":0-180}` · `{"cmd":"pan_delta","delta":±deg}` · `{"cmd":"snapshot"}`

The full contract (framing, health fields, pan semantics, code examples) is in [docs/PROTOCOL.md](docs/PROTOCOL.md).
Bring-up order, latency tuning, and failure modes are in [docs/WIRING.md](docs/WIRING.md).



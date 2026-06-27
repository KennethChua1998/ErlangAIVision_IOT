# SentinelEdge T1 — ESP32 Device Tier

Device tier (Role 4) of SentinelEdge, a 4-person Qwen Cloud Global AI Hackathon entry (Track 5, EdgeAgent). Deadline ~Jul 9 2026 — verify on the official rules page. Team spec: [docs/SPEC.md](docs/SPEC.md). Wire contract: [docs/PROTOCOL.md](docs/PROTOCOL.md).

## Architecture facts that override the spec

- The spec describes an HTTP-pull device API (`:81/stream`, `POST /control`, `GET /healthz`). That was **deliberately replaced** with single-socket WebSocket push — PROTOCOL.md is the source of truth for the device wire format. Do not "fix" the firmware back toward the spec's HTTP design.
- The ESP32 is a WS **client** dialing T2 (edge laptop) — never a server, never Internet-exposed. T2 in turn dials outbound to the backend's `WS /api/edge`; commands from the T4 app or the cloud model's `pan_camera` MCP tool ride down that chain.
- The firmware stays dumb: no rate limiting, no max-pans-per-event, no auth, no audit. Those guardrails live in the backend/relay per the spec — don't add them here.
- Health JSON field is `pan` (spec says `current_pan` — naming diverges; firmware wins until the team renames).

## Build & run

- `pio run -t upload` in `firmware/` — default env is `xiao_s3` (Seeed XIAO ESP32-S3 Sense, the board we own). Other envs: `wokwi` (emulator), `nano_esp32`, `esp32cam` (fallbacks).
- `firmware/src/secrets.h` (gitignored, copy from `secrets.h.example`): WiFi creds + receiver IP. Now a **fallback only** — runtime config is normally QR-provisioned into NVS.
- **QR provisioning** (`provisioning.cpp`): first boot with no NVS config (or BOOT held at reset) scans the app's pairing QR — `{s,p,h,o,path}` = Wi-Fi + receiver laptop IP:8765 — saves to NVS, reboots. `net_ws` reads NVS first, `secrets.h` as fallback. Skipped under `USB_STREAM` and `WOKWI_EMULATION` (no camera). Deps: `ArduinoJson` + `ESP32QRCodeReader`, `huge_app` partition. The QR carries **no edge token** — that belongs to the bridge.
- The laptop edge tier — receiver, bridge, command relay, MCP tools, and the device simulator (`simulate_device.py`) — lives in the sibling **SentinelEdge_LaptopEdge** repo, not here. This repo is firmware and its debug tools only.
- `tools/` holds the firmware debug viewers: `cam_serial_view.py` for USB-CDC frames and `qr_gray_view.py` for QR provisioning.
- No hardware: Wokwi setup in `firmware/wokwi.toml` + `diagram.json` — see [docs/SIMULATION.md](docs/SIMULATION.md).

## Conventions

- Prefer C++ (firmware) over pushing logic into Python helpers. The Python edge tier — receiver, bridge, and device simulator — lives in the SentinelEdge_LaptopEdge repo, not here.
- New uplink frame types get a new type byte; new commands get a new `"cmd"` value — receivers ignore unknown types, firmware ignores unknown commands (see the versioning section of PROTOCOL.md).
- Camera task is pinned to core 1, audio to core 0 — keep it that way; mixing them stutters the stream.

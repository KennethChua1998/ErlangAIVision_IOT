# Erlang AI Vision — IoT Camera

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE) [![PlatformIO](https://img.shields.io/badge/PlatformIO-ESP32-orange.svg)](firmware/platformio.ini)

The physical perception and actuation tier of **Erlang AI Vision**, built by **Littlebois Team** for the Qwen Global Hackathon EdgeAgent track. An ESP32-S3 camera streams evidence to a laptop edge agent and executes guarded pan, tilt, and snapshot actions chosen by local or cloud Qwen workflows.

The physical-device path can also be evaluated without hardware through the [Wokwi and protocol simulation options](#no-hardware-demo).

## Judge snapshot

- **Perceive:** JPEG video, microphone audio, and health telemetry.
- **Reason:** fast local detection and Qwen triage on LaptopEdge; Qwen Cloud escalation for selected events.
- **Act:** agent-selected pan, tilt, and snapshot commands reach the physical camera.
- **Private and resilient:** continuous media stays on LAN/USB, and local monitoring/control survives cloud loss.

~~~mermaid
flowchart LR
 I[ESP32-S3 camera<br/>this repo] <-->|Wi-Fi WS or USB-CDC| E[LaptopEdge<br/>models + local Qwen]
 E <-->|selected evidence/actions| C[Fullstack<br/>Qwen Cloud + Alibaba Cloud]
 C <-->|events/control| U[Web app]
~~~

## As built

- Default XIAO ESP32-S3 Sense target plus Nano ESP32, ESP32-CAM, Wokwi, and diagnostic environments.
- Wi-Fi: QR/NVS provisioning, JPEG video, PCM audio, health, snapshots, reconnect, and commands.
- USB-CDC: JPEG video, snapshots, health, and JSON commands without Wi-Fi.
- Smooth bounded dual-servo pan/tilt and shared command parsing.

## Hardware quick start

1. Connect pan signal to **GPIO2 / D1** and tilt to **GPIO4 / D3**.
2. Power servos from stable 5 V, join grounds, and add at least 470 µF across the servo rail.
3. For fixed development credentials, copy `firmware/include/secrets.example.h` to `firmware/include/secrets.h`; never commit it.
4. Build and upload:

~~~powershell
cd firmware
pio run -e xiao_s3 -t upload
pio device monitor
~~~

Current limits are pan **0–180°** and tilt **60–140°**; tilt is inverted for the current bracket.

See [Wiring and power](docs/WIRING.md) for pin assignments, servo power requirements, movement limits, and bring-up checks.

## Build targets

| Environment | Purpose |
|---|---|
| `xiao_s3` | default XIAO Wi-Fi build |
| `usb_stream` | XIAO USB-CDC build |
| `nano_esp32`, `esp32cam` | fallback boards |
| `wokwi` | real firmware logic without camera/audio |
| `cam_debug`, `qr_debug` | focused diagnostics |

Run builds from `firmware/`.

## No-hardware demo

- Wokwi validates real C++ boot, reconnect, commands, health, LED, and virtual-servo paths. See [SIMULATION.md](docs/SIMULATION.md).
- LaptopEdge's `src/transport/simulate_device.py` produces protocol-compatible synthetic media and responds to camera commands.

## Transport

| Path | Uplink | Downlink | Provisioning |
|---|---|---|---|
| Wi-Fi WebSocket | video, audio, health, snapshot | pan/tilt absolute or relative, snapshot | QR/NVS or development secrets |
| USB-CDC | video, health, snapshot | same JSON commands | host selects serial device |

LaptopEdge/backend owns authentication, authorization, rate limits, audit, and cloud credentials. Do not expose the local receiver publicly.

## Docs and repositories

- [System specification](docs/SPEC.md) · [Protocol](docs/PROTOCOL.md) · [Wiring](docs/WIRING.md) · [Simulation](docs/SIMULATION.md) · [USB](docs/USB_TRANSPORT.md) · [Checklist](docs/TODO.md)
- [LaptopEdge](https://github.com/KennethChua1998/ErlangAIVision_LaptopEdge)
- [Fullstack](https://github.com/nickyui99/erlang-ai-vision-fullstack)

Known gaps: final dual-servo hardware validation and USB audio (intentionally deferred). Wokwi does not emulate camera/audio.

## License

[MIT](LICENSE), copyright © 2026 Littlebois Team.
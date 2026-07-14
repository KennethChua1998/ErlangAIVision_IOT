# Judge-Facing Open-Source IoT Documentation Design

## Goal

Prepare the IoT firmware repository for public Qwen Cloud Global Hackathon review by adding an MIT license attributed to Littlebois Team and rebuilding the documentation around the current, implemented Erlang AI Vision system.

## Audience and success criteria

The primary audience is a Track 5 — EdgeAgent judge. The repository landing page must quickly establish that a physical ESP32-S3 camera perceives its environment, streams to a privacy-preserving laptop edge tier, and executes guarded pan, tilt, and snapshot actions selected by local or cloud Qwen agents.

The secondary audience is a developer reproducing the device. The documentation must provide accurate board, wiring, provisioning, transport, simulation, build, flash, and troubleshooting instructions that agree with the current firmware source.

Success means a reader can distinguish as-built behavior from deferred work, choose a supported PlatformIO environment, understand both transports, and navigate to the current LaptopEdge and Fullstack repositories without encountering obsolete architecture claims.

## Files and responsibilities

- `LICENSE`: standard MIT license with `Copyright (c) 2026 Littlebois Team`.
- `README.md`: judge-first public landing page, physical-device quickstart, system context, build matrix, visual callouts, safety, limitations, and documentation index.
- `docs/SPEC.md`: current multi-repository product and system specification; replace the obsolete HTTP/Next.js/ECS-era design.
- `docs/PROTOCOL.md`: authoritative Wi-Fi WebSocket and USB-CDC wire contracts, including pan, tilt, snapshot, audio, health, and extension rules.
- `docs/WIRING.md`: current board pin mappings, dual-servo wiring, power requirements, bring-up, and failure modes.
- `docs/SIMULATION.md`: current Wokwi workflow and LaptopEdge simulator workflow with correct repository paths.
- `docs/USB_TRANSPORT.md`: concise as-built USB transport reference rather than a future implementation plan.
- `docs/TODO.md`: only unfinished hardware validation, documentation assets, and genuinely deferred capabilities.

## Public README structure

1. Title `Erlang AI Vision — IoT Camera`, Track 5 label, license and platform badges, and one-sentence physical EdgeAgent value proposition.
2. Judge snapshot covering sensor inputs, physical outputs, transports, provisioning, privacy boundary, Qwen relationship, and no-hardware options.
3. Labeled future visual callouts—never broken image embeds—for:
   - `docs/assets/iot-camera-demo.gif`
   - `docs/assets/iot-camera-wiring.jpg`
   - `docs/assets/iot-system-architecture.png`
4. Mermaid system diagram from ESP32 through LaptopEdge and Alibaba-hosted backend to Qwen Cloud and Flutter.
5. EdgeAgent criteria mapping: perception, reasoning, action, latency/bandwidth behavior, privacy, and weak-network resilience.
6. As-built device capabilities and supported PlatformIO environment table.
7. Hardware quickstart for XIAO ESP32-S3 Sense: wiring, PlatformIO build/upload, QR pairing, local receiver, and expected telemetry.
8. No-hardware paths: Wokwi for firmware/control behavior and LaptopEdge simulator for realistic media.
9. Transport overview, safety guidance, repository links, known limitations, build verification, and license.

## Current system specification

`docs/SPEC.md` will describe the system that now exists across three repositories:

- **IoT camera:** ESP32-S3 firmware, QR/NVS provisioning, Wi-Fi WebSocket or USB-CDC transport, JPEG/audio/health uplink, and pan/tilt/snapshot downlink.
- **Laptop edge:** YOLO/YAMNet perception, agent filtering, local Qwen VLM triage, cloud/local/deterministic camera-control hierarchy, durable offline queue, recording, metrics, and signed clip upload.
- **Cloud/application:** FastAPI, Flutter, Firebase, Qwen Cloud, Alibaba ECI/ACR/RDS/OSS, realtime events, verification tools, and audit records.

The specification will include component boundaries, data flow, control flow, trust boundaries, offline behavior, event evidence handling, metrics, current model roles, supported deployment, judge walkthrough, and as-built/deferred status. It will remove obsolete claims about a Next.js application, direct ESP32 HTTP endpoints, Alibaba ECS, and old fixed model IDs where those no longer match current code.

## Supporting-document reconciliation

### Protocol

- Wi-Fi: binary `[type][timestamp][payload]` uplink and JSON text commands downlink.
- USB: newline-delimited `V`, `S`, and `H` uplink records plus JSON command lines downlink.
- Commands: absolute/relative pan and tilt plus snapshot.
- Health: RSSI, FPS, uptime, pan, tilt, heap, PSRAM, camera, microphone, and optional edge token on the provisioned Wi-Fi path.
- Unknown frame types and commands remain forward-compatible.

### Wiring

- Treat XIAO ESP32-S3 Sense as the primary target.
- Derive current pins from `firmware/src/boards.h`: pan GPIO2/XIAO D1 and tilt GPIO4/XIAO D3.
- Document two-servo power, common ground, capacitor, mechanical range, tilt inversion, and current configuration limits.
- Retain fallback Nano ESP32 and ESP32-CAM mappings only where they agree with source.

### Simulation

- Wokwi validates the real C++ command, health, reconnect, LED, and virtual-servo paths but not camera/audio peripherals.
- LaptopEdge `src/transport/simulate_device.py` provides realistic media and protocol behavior; commands must use its current path and CLI.

### USB transport

- Present `usb_stream` and `net_serial.cpp` as implemented.
- Explain that audio and QR provisioning are intentionally absent on USB.
- Point to `SentinelEdge_LaptopEdge/src/transport/serial_hub.py` and current bridge flags.
- Preserve Wi-Fi as the scalable multi-camera transport.

## Accuracy constraints

- Public brand is `Erlang AI Vision`; preserve SentinelEdge names in code identifiers, environment variables, pairing payloads, and repository paths where they remain real.
- License attribution is exactly `Copyright (c) 2026 Littlebois Team`.
- Do not claim hardware validation that has not been run on a physical device.
- Do not describe planned HTTP endpoints as implemented firmware behavior.
- Do not claim Wokwi emulates camera or microphone peripherals.
- Do not claim USB carries audio or performs QR provisioning.
- Do not expose Wi-Fi passwords, device tokens, or production credentials.
- Treat the LaptopEdge relay/backend as the authentication, rate-limit, audit, and cloud security boundary; the LAN/USB device protocol itself is intentionally simple.
- Use Mermaid as the immediately renderable architecture; visual asset callouts remain text until files exist.

## Verification

- Confirm the MIT license contains the exact Littlebois Team attribution.
- Check every internal Markdown link and referenced path.
- Compare documented board environments, pins, frame types, health fields, commands, and build flags against firmware source.
- Search all public docs for obsolete repository names, direct-HTTP architecture, Next.js, ECS, unsupported model claims, and future-plan wording presented as current behavior.
- Run `pio run` for feasible PlatformIO environments, prioritizing `xiao_s3`, `usb_stream`, and `wokwi`; report dependency or environment blockers honestly.
- Run `git diff --check` and confirm the final change scope is limited to the license and documentation.


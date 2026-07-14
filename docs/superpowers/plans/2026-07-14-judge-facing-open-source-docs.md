# Judge-Facing Open-Source IoT Documentation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Publish an MIT-licensed, judge-first IoT repository whose README, system specification, and hardware/transport guides accurately describe the current Erlang AI Vision implementation.

**Architecture:** `README.md` is the concise public landing page, `docs/SPEC.md` is the current cross-repository system contract, and the remaining guides own protocol, wiring, simulation, USB, and remaining-work details. Firmware source remains the authority for pins, commands, frame types, and PlatformIO environments.

**Tech Stack:** Markdown, Mermaid, PlatformIO, Arduino C++, ESP32-S3, WebSockets, USB-CDC, Qwen Cloud, Ollama/Qwen, Alibaba Cloud.

## Global Constraints

- Public brand: `Erlang AI Vision — IoT Camera`; preserve real SentinelEdge identifiers and paths.
- License: MIT, `Copyright (c) 2026 Littlebois Team`.
- Do not claim unperformed physical-hardware validation.
- Wi-Fi supports video/audio/health and QR provisioning; USB supports video/snapshot/health without audio or QR.
- Use text callouts for suggested visuals until actual assets exist.
- Remove obsolete Next.js, direct-device HTTP, ECS, and stale repository-name claims.

---

### Task 1: Add license and rewrite the judge-facing README

**Files:**
- Create: `LICENSE`
- Modify: `README.md`
- Reference: `firmware/platformio.ini`
- Reference: `firmware/src/boards.h`
- Reference: `firmware/src/main.cpp`

**Interfaces:**
- Consumes: implemented board environments, transports, provisioning, commands, and sibling-tier roles.
- Produces: GitHub-detectable MIT licensing and the judge-facing project entry point.

- [ ] Add the standard MIT license with the exact Littlebois Team attribution.
- [ ] Replace the README opening with Track 5 positioning, badges, judge snapshot, Mermaid architecture, and EdgeAgent criteria mapping.
- [ ] Add labeled future visual callouts for demo, wiring, and polished architecture assets without Markdown image embeds.
- [ ] Document current capabilities, board matrix, XIAO hardware quickstart, QR pairing, Wokwi, LaptopEdge simulation, transports, safety, limitations, build checks, related repositories, and documentation index.
- [ ] Verify all commands and referenced files against the repository.

### Task 2: Rewrite the current system specification

**Files:**
- Replace: `docs/SPEC.md`
- Reference: sibling LaptopEdge and Fullstack documentation already inspected during design.

**Interfaces:**
- Consumes: current three-repository component boundaries and deployed architecture.
- Produces: authoritative current-state product/system specification.

- [ ] Replace obsolete architecture with IoT camera, LaptopEdge, FastAPI/Flutter, Qwen Cloud/local Qwen, and Alibaba ECI/RDS/OSS tiers.
- [ ] Specify perception, reasoning, actuation, provisioning, event/evidence flow, offline behavior, security boundaries, metrics, and deployment.
- [ ] Map the implementation to EdgeAgent judging criteria and provide an evidence-oriented demo walkthrough.
- [ ] Separate as-built capabilities from deferred hardware validation and optional enhancements.

### Task 3: Reconcile hardware and transport guides

**Files:**
- Modify: `docs/PROTOCOL.md`
- Modify: `docs/WIRING.md`
- Replace: `docs/USB_TRANSPORT.md`
- Modify: `docs/SIMULATION.md`
- Replace: `docs/TODO.md`

**Interfaces:**
- Consumes: `boards.h`, `protocol.h`, `command_parse.cpp`, `main.cpp`, `net_ws.cpp`, `net_serial.cpp`, and PlatformIO environments.
- Produces: consistent operational references for both physical and simulated workflows.

- [ ] Document Wi-Fi binary framing, USB line framing, pan/tilt/snapshot commands, and complete health fields.
- [ ] Correct XIAO pan/tilt pins to GPIO2/D1 and GPIO4/D3; document dual-servo power and current ranges.
- [ ] Convert USB transport from implementation-plan language to concise as-built reference.
- [ ] Correct Wokwi and LaptopEdge simulator paths/commands.
- [ ] Reduce the remaining-work guide to genuine hardware validation, visual assets, USB audio, and optional packaging.

### Task 4: Validate documentation and firmware builds

**Files:**
- Verify: `LICENSE`
- Verify: `README.md`
- Verify: `docs/*.md`
- Verify: `firmware/platformio.ini`

**Interfaces:**
- Consumes: all documentation changes.
- Produces: evidence that public docs are internally consistent and firmware still builds where the local toolchain permits.

- [ ] Run `git diff --check` and scan for obsolete architecture/repository wording.
- [ ] Validate every relative Markdown link and referenced local path.
- [ ] Compare documented board environments, pins, commands, frame types, and health fields to source.
- [ ] Run `pio run -e xiao_s3`, `pio run -e usb_stream`, and `pio run -e wokwi` from `firmware/`.
- [ ] Report dependency/network/hardware blockers explicitly; do not convert skipped physical checks into pass claims.
- [ ] Confirm final scope is limited to `LICENSE`, public documentation, design specification, and this implementation plan.


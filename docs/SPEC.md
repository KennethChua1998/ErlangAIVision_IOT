# Erlang AI Vision — Current System Specification

**Team:** Littlebois Team · **Track:** Qwen Global Hackathon — EdgeAgent

## Product and EdgeAgent fit

Erlang AI Vision turns a low-cost camera into a privacy-aware physical agent. The IoT tier perceives and acts, LaptopEdge performs continuous local inference and local Qwen triage, and the cloud tier performs deeper Qwen analysis, coordination, evidence storage, and user workflows.

| Property | As-built approach |
|---|---|
| Perception | ESP32 JPEG video, PCM audio, and health |
| Reasoning | local detectors/Qwen; Qwen Cloud for selected ambiguous events |
| Physical action | guarded pan, tilt, and snapshot |
| Privacy | continuous media stays on LAN/USB; selected evidence is uploaded |
| Resilience | local inference and control continue without cloud |
| Observability | health, route, latency, decision, evidence, and action records |

## Architecture

~~~mermaid
flowchart LR
 D[IoT camera<br/>ESP32-S3] <-->|Wi-Fi WS or USB-CDC| L[LaptopEdge<br/>detectors + local Qwen]
 L <-->|events/evidence/actions| B[Fullstack backend<br/>Qwen Cloud]
 B --> A[Alibaba Cloud<br/>ECI + RDS + OSS]
 B <-->|API/realtime| W[Web app]
~~~

## Component responsibilities

**IoT camera (this repository):** captures media, reports health, provisions Wi-Fi/edge destination by QR/NVS, reconnects, accepts absolute/relative pan/tilt and snapshot requests, and moves servos smoothly within bounds. It opens no Internet-facing endpoint.

**LaptopEdge:** terminates Wi-Fi/USB transport; runs local vision/audio models and local Qwen; buffers evidence/events; enforces device ownership, command ranges/rates, and audit; relays selected evidence; and provides a software camera simulator.

**Fullstack/cloud:** compiles natural-language monitoring intent, orchestrates Qwen Cloud analysis, runs backend workloads on Alibaba Cloud ECI, persists data in RDS, stores selected evidence in OSS, powers the web experience, and delivers alerts. Model deployment IDs are configuration, not protocol contracts.

## Data and action flow

1. Device streams JPEG and, on Wi-Fi, PCM audio to LaptopEdge.
2. LaptopEdge runs detection and retains a short local evidence window.
3. A rule/model trigger creates a structured candidate event.
4. Local Qwen dismisses, summarizes, or requests more evidence.
5. Policy-selected evidence may escalate to Qwen Cloud.
6. Backend records the decision, stores evidence, updates UI, and alerts.
7. Authorized action returns through LaptopEdge; firmware clamps and smoothly executes it.

## Device contract

Wi-Fi uses an outbound WebSocket with binary video/audio/health/snapshot frames and JSON commands. USB-CDC uses newline-delimited `V`, `S`, and `H` uplink plus JSON command lines; it intentionally omits audio and QR provisioning. See [PROTOCOL.md](PROTOCOL.md).

Primary XIAO wiring: pan GPIO2/D1 (0–180°), tilt GPIO4/D3 (60–140°, inverted), stable 5 V servo power, common ground, and at least 470 µF. See [WIRING.md](WIRING.md).

## Trust, safety, and offline behavior

The device-to-LaptopEdge hop is a trusted LAN or physical USB boundary and carries no cloud credential. LaptopEdge authenticates upstream actors, validates ownership and commands, rate-limits action, and records audits. Backend credentials remain server-side; OSS evidence should be private with time-limited access and configurable retention.

Device reconnects after network/receiver loss. LaptopEdge continues inference/control and buffers events without cloud. Cloud enrichment, remote UI, and alerts degrade explicitly rather than blocking local monitoring.

## Judge walkthrough

1. Show hardware, live media, and health.
2. Demonstrate local perception with cloud disabled.
3. Select a natural-language monitoring agent and trigger an event.
4. Show local triage and selected Qwen Cloud escalation.
5. Request pan/tilt/snapshot and show physical action.
6. Show evidence, metrics, and ECI/RDS/OSS deployment proof.
7. Disconnect cloud briefly and show continued local operation.

Judge-visible metrics: device FPS/RSSI/uptime/heap/PSRAM/camera/mic and position; model route; edge/cloud latency; reasoning summary; command origin/result; upload/alert state.

## Status

**As built:** multi-target firmware; Wi-Fi and USB transports; QR/NVS provisioning; Wi-Fi video/audio/health; USB video/health/snapshot; shared pan/tilt/delta/snapshot commands; Wokwi and software simulation; companion local-Qwen and Qwen-Cloud tiers.

**Remaining:** final dual-servo USB hardware validation, demo GIF/photo, deployment recording, and optional USB audio.

Repositories: [LaptopEdge](https://github.com/KennethChua1998/ErlangAIVision_LaptopEdge) · [Fullstack](https://github.com/nickyui99/erlang-ai-vision-fullstack). Source is authoritative if docs diverge. Licensed under [MIT](../LICENSE).
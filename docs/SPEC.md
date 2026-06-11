# SentinelEdge — Personalized Surveillance EdgeAgent
### Specification — Qwen Cloud Global AI Hackathon, Track 5 (EdgeAgent) · Team of 4

> Architecture diagram: `sentineledge-architecture.drawio` (open at app.diagrams.net)
>
> **Note (this repo):** the device API described under Role 4 and "ESP32 ↔ Laptop" below is the
> original HTTP-pull design. The implemented firmware deliberately replaced it with single-socket
> WebSocket push — see [PROTOCOL.md](PROTOCOL.md) for the wire contract that is actually built.

---

## 1. Project Overview & Goals

SentinelEdge is a personalized, runtime-configurable surveillance system. A user defines plain-language **agents** from their phone (e.g. *"watch the front door for strangers after 9pm"*, *"alert me if Grandma falls in the living room"*, *"office after-hours intrusion"*, *"smoke alarm / breaking glass / baby crying >30s"*). Cheap edge hardware (ESP32-S3 + camera + mic + pan servo) perceives; a laptop runs fast local models and a small **local Qwen** to triage; **Qwen Cloud** performs deep multimodal verification, writes human summaries, and — via **MCP tools** — can physically pan the camera to double-check before alerting.

**Track 5 fit.** Track 5 asks for "Qwen-powered physical devices that perceive via edge sensors, reason via cloud APIs/Skills, and act locally," judged on edge-cloud orchestration under bandwidth/latency constraints, privacy-aware data handling, and graceful degradation in offline/weak-network scenarios. SentinelEdge maps 1:1:

| Track 5 theme | SentinelEdge answer |
|---|---|
| Edge-cloud orchestration under bandwidth/latency constraints | Three-stage Qwen cascade: ~36,000 frames/hr handled locally; only ~5 escalations/hr reach the cloud |
| Privacy-aware data handling | Raw streams never leave the LAN; ESP32 is never Internet-exposed; clips live in the user's own OSS bucket behind short-TTL signed URLs |
| Graceful degradation offline | Circuit breaker flips reasoning to local Qwen3.5; LAN alerts continue; events queue idempotently and re-verify on recovery |
| "Act locally" | `pan_camera` tool: the model (and user) physically moves the camera; servo actuation on-device |

**Goals**
- G1: Add/configure surveillance agents at **runtime** from a phone — no redeploy.
- G2: Home **and** office surveillance from the same agent model.
- G3: Emergency use: fall / intrusion / fire-smoke / glass-break / scream → push alert + clip + AI summary in seconds.
- G4: Stay inside the Qwen free quota by escalating only genuinely ambiguous or high-severity events.
- G5: Keep working (degraded) when the cloud or the Internet is down.

---

## 2. Judging Criteria Alignment

| Criterion | Weight | Where SentinelEdge scores |
|---|---|---|
| **Technical Depth & Engineering** | 30% | **MCP server + Qwen-Agent orchestrator** (rubric names MCP explicitly); **active verification loop** — the model calls `pan_camera` then `get_live_snapshot` to physically re-check before deciding; three-stage **Qwen cascade** with confidence-band routing; context caching of per-agent prompts; quantified funnel metrics (frames → events → local-resolved → cloud calls, tokens, latency) |
| **Innovation & AI Creativity** (architecture quality, modularity, error handling, clean code) | 30% | One-client-two-tiers OpenAI-compatible pattern (same code path for Ollama and DashScope); pluggable `BaseDetector` interface; named resilience patterns — retry w/ exponential backoff, **circuit breaker**, offline queue with **idempotent event IDs** (at-least-once delivery); agent **state machine** (`disarmed → armed → triggered → cooldown`); clean 4-package repo layout + docker-compose |
| **Problem Value & Impact** | 25% | ~$15 hardware + your own bucket vs. subscription cameras with fixed rules; **rules written in plain language at runtime**; authentic pain points: elderly fall monitoring, small-office after-hours; edge tier works with **any MJPEG/RTSP camera**, not just ESP32 → open-source adoption path |
| **Presentation & Documentation** | 15% | This SPEC + architecture diagram + sequence flows; **pipeline debug view** in-app (YOLO boxes, YAMNet scores, compiled prompt + verdict JSON side-by-side); metrics panel; 3-minute demo script with pan + degradation moments |

---

## 3. System Architecture Overview

Four tiers (see diagram), with **Qwen at every tier that can hold one**:

1. **Device tier — ESP32-S3 (Arduino C++).** Captures MJPEG video + 16 kHz PCM audio, exposes `/control` for pan, `/snapshot`, `/healthz`. LAN-only.
2. **Laptop edge tier (Python).** Stream ingestion → **Stage 1** reflex detectors (YOLOv8n, YAMNet) on every frame → event filter/debounce → **Stage 2** local Qwen3.5-0.8B triage via Ollama → **escalation router + circuit breaker** → clip recorder, offline queue, command relay, metrics.
3. **Cloud tier — FastAPI on Alibaba Cloud ECS.** **Stage 3**: Qwen-Agent orchestrator (`qwen-plus`, function calling) + `qwen3-vl-plus` / `qwen3-asr-flash`; **SentinelEdge MCP server** (tools incl. `pan_camera`); agent compiler; OSS clip storage; events DB; Telegram/Web-Push notifier. This tier is the target of the mandatory Proof-of-Alibaba-Cloud-Deployment recording.
4. **Client tier — single Next.js full-stack app** (mobile-first, one repo). Runtime agent CRUD, live view with pan buttons, event feed + debug view, metrics panel, emergency alerts.

### 3.1 The Three-Stage Qwen Cascade (core design)

The ESP32 pushes ~10 fps = **36,000 frames/hour, continuously**. No VLM can sit on that stream, and most of it is an empty hallway. Each stage answers the question it is cheap enough to answer:

| Stage | Runs on | Latency | Question | Cost |
|---|---|---|---|---|
| **1 — Reflex**: YOLOv8-nano + YAMNet | every frame / audio window | ~10–100 ms | "Is there a *person/object/sound-class* at all?" | free, local |
| **2 — Triage**: `qwen3.5:0.8b` (Ollama) | candidate events only (1–2 keyframes) | ~1–3 s CPU | "Does this scene *match the user's rule*?" → `{match, confidence, severity}` | free, local |
| **3 — Verify**: `qwen3-vl-plus` + `qwen-plus` (Model Studio) | uncertain band or med/high severity only | ~2–5 s + tokens | Deep verification, summary, tool actions (pan, alert) | metered, cloud |

Why Qwen3.5-0.8B specifically: it is a unified vision-language model (vision encoder built in), ~1.77 GB safetensors (~700 MB Q4 GGUF), runs on plain CPU, supports tool calling, and is one `ollama pull qwen3.5:0.8b` away. If the demo laptop has ≥16 GB RAM or any GPU, bump Stage 2 to `qwen3.5:2b` or `4b` — rule-following and vision reliability improve per size step and false escalations drop.

**Typical hourly funnel (log this — it's the judging story):**
`36,000 frames → Stage 1 fires ~20× → local Qwen resolves ~15 → ~5 cloud calls.`

### 3.2 One client, two tiers (pattern)

Both Ollama and DashScope expose the OpenAI-compatible API, so one client class serves both tiers — the router only swaps `base_url` + `model`:

```python
from openai import OpenAI

class QwenTier:
    def __init__(self, base_url: str, model: str, api_key: str = "ollama"):
        self.client = OpenAI(base_url=base_url, api_key=api_key)
        self.model = model

LOCAL = QwenTier("http://localhost:11434/v1", "qwen3.5:0.8b")
CLOUD = QwenTier("https://dashscope-intl.aliyuncs.com/compatible-mode/v1",
                 "qwen3-vl-plus", api_key=os.environ["DASHSCOPE_API_KEY"])
```

Same prompt template, two brains. (Demo moment: run the identical agent prompt on both and show the verdicts.)

---

## 4. Hardware Specification

### 4.1 Primary — Seeed XIAO ESP32-S3 Sense
- ESP32-S3R8, dual-core Xtensa LX7 @ 240 MHz, **8 MB PSRAM**, 8 MB flash, 2.4 GHz Wi-Fi + BLE 5.
- Detachable **OV2640** camera (some units OV3660); **onboard PDM digital microphone**; microSD slot.
- PSRAM + onboard mic let it stream camera **and** audio simultaneously — the original ESP32 cannot.

### 4.2 Pan servo (actuation — new)
- **SG90 micro-servo** (~$2) on the breadboard; camera mounted on the horn (tape/cardboard bracket is hackathon-legal).
- Wiring: brown → GND (**common ground with the board**), red → 5V rail, orange (signal) → **D0 / GPIO1** on the XIAO.
- Add a **470 µF electrolytic cap** across the servo's 5V/GND. Servo stall current + streaming camera **will brown-out a weak USB port** — this is the #1 cause of mysterious reboots. Use a quality **5 V / ≥1.5–2 A** supply (or a separate servo supply with common ground).
- Firmware: `ESP32Servo` lib (LEDC PWM, 50 Hz). Sweep in 2–3° steps per 20 ms to avoid jerk. Report `current_pan` in `/healthz`. Mechanical range clamp 0–180°.
- **ESP32-CAM fallback pin:** signal on **GPIO14** (avoid GPIO12 — boot-strapping pin; GPIO4 is the flash LED).

### 4.3 Microphone
- XIAO Sense: onboard PDM mic via I2S `PDM_MONO_MODE`, 16 kHz, 16-bit — matches both YAMNet and Qwen ASR input.
- Bare ESP32-S3 / ESP32-CAM fallback: **INMP441 I2S** mic (WS, SCK, SD → e.g. GPIO2/14/15 on AI-Thinker, `I2S_NUM_1`).

### 4.4 Breadboard / power notes
- Power via USB-C **5 V / ≥1.5 A** (camera streaming alone draws 300–400 mA; servo adds spikes).
- Keep within ~10 m of the AP; a U.FL 2.4 GHz antenna helps the XIAO.
- microSD inserted → local clip buffer for degraded mode.

### 4.5 Fallback board — AI-Thinker ESP32-CAM
- Cheaper (~$9), OV2640, but no onboard mic (add INMP441), PCB-trace antenna, power-touchy, and the original ESP32 cannot run camera + audio together at usable frame rates. Use only if the S3 is unavailable; drop to QVGA.

### 4.6 Firmware approach — Arduino framework (C++)
Chosen for speed: `esp32-camera` + `CameraWebServer` example gives a working MJPEG server in an hour; `ESP32Servo`, WebSockets, and Wi-Fi libs are mature; FreeRTOS is still exposed (pin camera to core 1, audio to core 0). ESP-IDF offers finer I2S/DMA control but costs setup time a hackathon doesn't have.

---

## 5. Degradation & Resilience (named patterns)

### 5.1 Escalation router + circuit breaker

```python
async def handle_candidate_event(evt, agent):
    verdict = await triage_local(evt.keyframes, agent)      # Stage 2: qwen3.5:0.8b, format=json, temp=0
    metrics.incr("stage2_triage")
    if verdict.confidence < agent.escalation.drop_below and verdict.severity == "low":
        return drop(evt)                                     # clearly nothing
    if verdict.confidence > agent.escalation.resolve_above and verdict.severity == "low":
        return log_local(evt, verdict)                       # resolved on-laptop, zero cloud cost
    return await escalate(evt, agent, verdict)               # uncertain band OR med/high severity

async def escalate(evt, agent, local_verdict):
    if breaker.is_closed():
        try:
            return await cloud_verify(evt, agent, timeout=8) # Stage 3 via orchestrator
        except (Timeout, ConnectionError, ServerError, RateLimited):
            breaker.record_failure()                         # 3 failures / 60 s -> OPEN for 30 s
    verdict = await verify_local(evt, agent, model="qwen3.5:4b")  # degraded brain (or 0.8b)
    verdict.degraded = True
    reverify_queue.put(evt.id)                               # idempotent event_id
    return verdict
```

- **Retry with exponential backoff** (3 attempts, jitter) wraps each cloud call *inside* the breaker.
- **Circuit breaker**: CLOSED → (3 failures/60 s) → OPEN (30 s) → HALF-OPEN probe → CLOSED on success. On recovery, the **re-verify queue** replays queued events through cloud Qwen and upgrades stored verdicts/summaries in place; idempotent `event_id`s make replay safe (at-least-once delivery).

### 5.2 Two failure modes, different behavior

| Failure | Reasoning | Alerts | Storage |
|---|---|---|---|
| **DashScope down, Internet up** | Local Qwen verdicts, badged `degraded: true` (amber in UI) | Telegram + push still fire ("unverified by cloud") | OSS uploads continue |
| **Internet fully down** | Local Qwen verdicts | **LAN-local alerts** — app served from the laptop, plus laptop speaker beep | Clips to laptop disk (+ ESP32 microSD buffer); everything queues |

Because Qwen3.5 supports tool calling even at 0.8B, degraded mode keeps a **restricted local toolset** — `pan_camera` (via the relay, LAN), `save_clip`, `send_local_alert` — so the system still *acts*, not just records, when offline.

### 5.3 Agent state machine
`disarmed → armed → triggered → cooldown → armed`. `degraded` is a system-level flag, orthogonal to agent state. No ad-hoc booleans; transitions are logged to the event timeline.

---

## 6. Tool Use — SentinelEdge MCP Server

The backend exposes an **MCP server** (Python `mcp` SDK / FastMCP). The orchestrator is a **Qwen-Agent** assistant on `qwen-plus` with the MCP toolset (Qwen-Agent supports MCP natively; plain `tools=` function calling is the time-crunch fallback — same registry).

| Tool | Args | Effect | Guardrails |
|---|---|---|---|
| `get_live_snapshot` | `device_id` | Fresh JPEG via backend → edge WS → ESP32 `/snapshot` | ≤1 per 2 s per device |
| `pan_camera` | `device_id`, `mode: absolute\|relative`, `angle_deg` | Servo move via relay → `POST /control` | clamp 0–180°; ≤1 pan / 5 s; **≤3 auto-pans per event**; auto return-to-home after event closes; manual user pan overrides and pauses auto-pan 60 s |
| `query_recent_events` | `location`, `window_minutes` | Recent event summaries (context: "3rd person at this door tonight") | read-only |
| `get_event_clip` | `event_id` | Signed OSS URL | TTL ≤10 min |
| `arm_agent` / `disarm_agent` | `agent_id` | State-machine transition | every call audit-logged |
| `send_emergency_alert` | `event_id`, `severity`, `summary` | Telegram `sendPhoto` + Web Push | dedupe + per-agent cooldown |

**`pan_camera` schema (as given to the model):**
```json
{
  "name": "pan_camera",
  "description": "Pan the camera to bring a subject into frame. Follow with get_live_snapshot to re-check.",
  "parameters": {
    "type": "object",
    "properties": {
      "device_id": {"type": "string"},
      "mode": {"type": "string", "enum": ["absolute", "relative"]},
      "angle_deg": {"type": "number"}
    },
    "required": ["device_id", "mode", "angle_deg"]
  }
}
```

### 6.1 Active verification loop (the demo's best moment)
1. Edge escalates an event → orchestrator loads the agent's compiled prompt.
2. `qwen-plus` assesses the keyframes (vision via `qwen3-vl-plus`).
3. Subject half out of frame / uncertain → model calls `pan_camera(relative, +20)`.
4. Waits ~1.5 s → `get_live_snapshot` → re-assesses with the fresh frame.
5. Repeats at most 3 pans → emits verdict JSON → actions (alert / log / ignore) → camera auto-homes when the event closes.

Every tool invocation lands in the event timeline (audit), which the app's debug view renders — an AI that physically moves its own eye to double-check, fully visible to judges.

**Control path (privacy-preserving):** the ESP32 is LAN-only, so the cloud can never reach it directly. Commands flow app/MCP → backend → **persistent WS `/api/edge`** → laptop command relay → `http://esp32/control`. The same WS carries config sync down and snapshots/heartbeats up.

---

## 7. Agent Model (runtime-configurable)

```json
{
  "id": "agt_front_door_night",
  "name": "Front Door Night Watch",
  "location": "front_door",
  "device_id": "esp32cam-01",
  "sensors": ["camera", "microphone"],
  "nl_rule": "Alert me if an unfamiliar person lingers at the front door after 9pm.",
  "detection_pipeline": {
    "vision": { "detector": "yolov8n", "classes": ["person"], "min_dwell_seconds": 4, "roi": null },
    "audio":  { "detector": "yamnet", "events": ["knock", "glass break"], "min_score": 0.5 }
  },
  "escalation": {
    "drop_below": 0.30,
    "resolve_above": 0.85,
    "always_escalate_severity": ["medium", "high"]
  },
  "actuation": { "allow_auto_pan": true, "home_angle": 90, "max_pans_per_event": 3 },
  "schedule": { "days": ["*"], "start": "21:00", "end": "06:00" },
  "actions": ["record_clip", "qwen_verify", "notify_push", "notify_telegram"],
  "severity_default": "high",
  "state": "armed",
  "enabled": true
}
```

**Lifecycle.** Created/edited from the phone → `POST/PUT /api/agents` → the **Agent Compiler** turns `nl_rule` + `detection_pipeline` into (a) a Qwen system prompt + JSON output schema (used by *both* Stage-2 local triage and Stage-3 cloud verification — same template, two tiers) and (b) an edge config (which detectors/classes/thresholds to run). The compiled edge config is pushed to the laptop over the `/api/edge` WS, so changes take effect at runtime with no redeploy.

**Compiled prompt (example):**
> *"You are a surveillance verification agent for location 'front_door'. User rule: 'Alert me if an unfamiliar person lingers at the front door after 9pm.' You receive video keyframes (and optional audio transcript). Decide if the rule is satisfied. You may call tools to pan the camera or fetch a fresh snapshot if the scene is ambiguous. Respond ONLY as JSON: {\"triggered\": bool, \"confidence\": 0-1, \"severity\": \"low|medium|high\", \"summary\": string, \"recommended_action\": \"notify|escalate|ignore\"}."*

Stage-2 local triage uses the same prompt minus the tool paragraph, with Ollama structured outputs (`format` = JSON schema) and `temperature 0` — the 0.8B model's JSON is occasionally brittle, so the schema constraint is mandatory, not optional.

---

## 8. Component Specs by Team Role (4-person split)

### Role 1 — Backend + Qwen Cloud + MCP + storage (Alibaba Cloud)
- FastAPI on **ECS** (the Proof-of-Deployment recording targets this box). REST + SSE + WS `/api/edge` hub; simple token auth.
- **MCP server** (FastMCP) with the §6 tool registry; **Qwen-Agent orchestrator** on `qwen-plus`.
- Qwen calls (Singapore intl): OpenAI-compatible `https://dashscope-intl.aliyuncs.com/compatible-mode/v1` or native multimodal endpoint. Vision → `qwen3-vl-plus` (frames passed as a `video` content item with `fps` so the model understands timing; cheap tier `qwen3-vl-flash`). Audio → `qwen3-asr-flash`. Check the console for Qwen3.5 API-tier equivalents — if live, using them gives the clean "0.8B local → flagship Qwen3.5 cloud, same family" narrative.
- **OSS** bucket: clips + thumbnails, signed/STS URLs (TTL ≤10 min), lifecycle rule to expire old clips.
- DB: Postgres (RDS) or SQLite. Tables: `agents`, `events`, `alerts`, `devices`, `tool_audit`.
- Notification service: Telegram Bot API (`sendPhoto` with thumbnail + summary) + Web Push (VAPID).
- Cost controls: enable Model Studio **"Free Quota Only"**; context-cache per-agent system prompts; downscale frames ≤360p, 4–6 frames/event.

### Role 2 — Laptop edge compute (Python)
- Ingestion: `cv2.VideoCapture("http://<esp32>:81/stream")` + WS audio client.
- **Pluggable detectors**: `detectors/base.py` (`BaseDetector.process(frame|audio) -> Detection[]`) → `YoloDetector` (`yolov8n.pt`), `YamnetDetector` (TF-Hub, 16 kHz, 0.96 s frames; map to glass-break / scream / smoke-alarm / crying / gunshot). New modalities drop in without touching the pipeline.
- Event filter: per-agent class match, ROI, dwell debounce (≥3 s), schedule.
- **Stage-2 triage client**: Ollama `qwen3.5:0.8b` (auto-upgrade to `2b`/`4b` if RAM/GPU available).
- **Escalation router + circuit breaker + offline queue** (§5) and the **command relay** (WS client; forwards pan/snapshot/config to ESP32).
- Clip recorder (5–10 s + keyframes) and the **funnel metrics logger**.

### Role 3 — Mobile/web app (single Next.js full-stack repo)
- Next.js App Router + Tailwind + shadcn/ui, mobile-first; API routes proxy the FastAPI backend.
- Screens: agent list + create/edit (all schema fields incl. auto-pan toggle); **live view with pan buttons ◀ ▶ ⌂**; event feed (SSE) with **pipeline debug view** (YOLO boxes, YAMNet top-3 scores, compiled prompt + verdict JSON side-by-side, tool-call timeline); **metrics panel** (filter ratio, cloud calls, tokens, degraded badge); emergency alert cards.
- Web Push subscription flow; Telegram chat-id link in settings.

### Role 4 — ESP32 firmware (Arduino C++)
- Camera init (`esp32-camera`), MJPEG server `:81/stream`; PDM/I2S capture → WS binary audio push.
- `POST /control {"pan": 90}` or `{"pan_delta": +15}` (clamped, smoothed); `GET /snapshot` (single JPEG); `GET /healthz {rssi, fps, uptime, current_pan}`.
- Servo via `ESP32Servo` (D0/GPIO1); camera task pinned core 1, audio core 0; Wi-Fi reconnect/backoff; optional SD clip buffer.

---

## 9. API Design

### ESP32 ↔ Laptop (LAN)

> **Superseded for the built firmware** — the device speaks the single-socket WS-push protocol in
> [PROTOCOL.md](PROTOCOL.md). Capability mapping: `:81/stream` → type `0x01` video frames ·
> `/ws-audio` → type `0x02` audio frames · `POST /control` → `{"cmd":"pan"|"pan_delta"}` ·
> `GET /snapshot` → `{"cmd":"snapshot"}` + type `0x04` reply · `GET /healthz` → type `0x03`
> health frame at 1 Hz (field `pan`, not `current_pan`).

| Endpoint | Purpose |
|---|---|
| `GET :81/stream` | multipart/x-mixed-replace MJPEG |
| `WS /ws-audio` | binary 16 kHz PCM frames |
| `POST /control` | `{"pan": 0-180}` or `{"pan_delta": ±deg}` |
| `GET /snapshot` | single fresh JPEG |
| `GET /healthz` | `{rssi, fps, uptime, current_pan}` |

### Laptop ↔ Backend (HTTPS/WSS)
| Endpoint | Purpose |
|---|---|
| `POST /api/events` | `{event_id, agent_id, device_id, ts, type, stage1, stage2_verdict, frames[], clip_ref, degraded}` |
| `POST /api/clips` | multipart clip upload → OSS key + signed URL |
| `GET /api/agents/active` | pull compiled edge configs (boot/resync) |
| `WS /api/edge` | bidirectional: config + tool commands (pan/snapshot) down; snapshots, heartbeats, queued replays up |

### App ↔ Backend
| Endpoint | Purpose |
|---|---|
| `GET/POST/PUT/DELETE /api/agents` | runtime agent CRUD |
| `GET /api/events?since=` · `GET /api/stream/events` (SSE) | feed |
| `GET /api/live/:device` | MJPEG proxy + latest snapshot |
| `POST /api/devices/:id/pan` | user pan (same relay path as the model's tool) |
| `POST /api/alerts/test` | fire a test emergency (demo insurance) |

### MCP tools
See §6 — `get_live_snapshot`, `pan_camera`, `query_recent_events`, `get_event_clip`, `arm_agent`, `disarm_agent`, `send_emergency_alert`.

---

## 10. Data Flows

**Normal loop.** ESP32 streams → Stage 1 on every frame → filter drops non-matches. Zero cloud calls, zero cost.

**Escalation.** Stage-1 fire → debounced event → Stage-2 local Qwen triage → router: drop / log-local / escalate. On escalate: clip → OSS, event → backend → orchestrator (compiled prompt) → `qwen3-vl-plus` (+ ASR transcript if audio) → verdict JSON → DB → SSE to app.

**Active verification.** During Stage 3, the model may pan and re-snapshot (≤3×) before deciding (§6.1).

**Emergency.** High-severity Stage-1/2 signal (glass break, person in no-entry zone after hours, fall posture) → fast-path escalate → Qwen confirms + one-line summary → Telegram `sendPhoto` + Web Push + red card in app. Latency note: for true emergencies the local alert fires **immediately**, with the cloud confirmation attached asynchronously when it returns (1–3 s later).

**Degraded — DashScope down.** Breaker opens → local Qwen verdicts (badged) → alerts still fire → re-verify queue replays on recovery and upgrades verdicts in place.

**Degraded — Internet down.** Local Qwen reasons; LAN alerts; clips to disk/SD; full queue-and-replay on reconnect.

---

## 11. Tech Stack

| Layer | Choice | Why |
|---|---|---|
| Firmware | Arduino-ESP32 (C++), esp32-camera, ESP32Servo | fastest proven path; user's choice |
| Edge reflex | Ultralytics YOLOv8n, YAMNet (TF-Hub), OpenCV | real-time on laptop; 80 COCO classes / 521 audio classes |
| Edge triage | **Ollama + qwen3.5:0.8b** (→2b/4b) | local Qwen with vision; OpenAI-compatible; structured outputs |
| Backend | FastAPI on Alibaba ECS | async; deployment proof; WS hub |
| Cloud models | qwen3-vl-plus · qwen3-asr-flash · qwen-plus/max (SG intl) | vision+video / speech / reasoning+tools |
| Orchestration | **Qwen-Agent + MCP (FastMCP)** | rubric names MCP; active verification |
| Storage | Alibaba OSS + Postgres/SQLite | signed URLs, lifecycle, Alibaba-native |
| App | Next.js + Tailwind + shadcn/ui, SSE | one full-stack repo, mobile-first |
| Alerts | Telegram Bot API + Web Push | 2-line integration, instant |

**Repo layout** (modularity signal for judges):
```
sentineledge/
├── firmware/          # Arduino C++ (Role 4)
├── edge/              # Role 2: ingest.py, detectors/{base,yolo,yamnet}.py, triage.py, router.py, relay.py, queue.py
├── backend/           # Role 1: api/, mcp_server.py, orchestrator.py, compiler.py, notify.py, storage.py
├── app/               # Role 3: Next.js
├── docker-compose.yml # edge + backend local dev
└── docs/              # SPEC.md, sentineledge-architecture.drawio, sequence diagrams
```

---

## 12. Metrics & Observability
- Funnel counters: `frames_total`, `stage1_events`, `stage2_resolved_local`, `cloud_calls`, `degraded_events`.
- Per-tier latency p50/p95; tokens in/out per cloud call; pans per event.
- Surfaced in the app metrics panel and printed as a one-liner in the demo:
  *"Last hour: 36,000 frames → 22 events → 17 resolved by local Qwen → 5 cloud calls."*

---

## 13. Milestones & Demo Plan

| Milestone | Target |
|---|---|
| M1 (Day 1 AM) | ESP32 MJPEG in browser + OpenCV ingest; servo sweep test |
| M2 (Day 1 PM) | Stage 1 (YOLO/YAMNet) events; Ollama `qwen3.5:0.8b` triage returns schema-valid JSON |
| M3 (Day 2 AM) | FastAPI on ECS; `qwen3-vl-plus` verification; OSS upload; router + breaker end-to-end |
| M4 (Day 2 PM) | Next.js: agent CRUD, live view + pan buttons, SSE feed |
| M5 (Day 3 AM) | MCP server + Qwen-Agent active verification (pan → snapshot → re-assess); Telegram/push; degraded mode + re-verify queue |
| M6 (Day 3 PM) | Debug view + metrics panel; polish; record Proof-of-Deployment + 3-min video; README + LICENSE |

**3-minute demo script**
1. **0:00** — Phone: create an agent in plain English: *"Alert me if someone breaks the window or lingers at the door after 9pm."* Toggle auto-pan on.
2. **0:25** — Show the breadboard (camera on servo). Live view; tap ◀ ▶ — the camera physically pans.
3. **0:50** — Teammate walks to the door → Stage 1 fires → debug view shows local Qwen's triage JSON → cloud verdict card with summary appears.
4. **1:30** — **Active verification:** teammate stands half out of frame → watch the camera pan *itself*, re-snapshot, then confirm. Show the tool-call timeline.
5. **2:00** — Glass-break sound → **emergency** Telegram alert with clip thumbnail pops on the phone.
6. **2:20** — Pull the router. Next event is still triaged by local Qwen, badged *"unverified"*. Reconnect → re-verify queue upgrades the verdict live.
7. **2:45** — Metrics panel: the funnel line. Close: *"raw video never leaves the LAN; clips live in our own OSS bucket; five cloud calls an hour."*

---

## 14. Stretch Goals & Limitations / Risks

**Stretch:** multi-camera; tilt servo (pan-tilt bracket); pose-based fall detection feeding Stage 2; weekly natural-language digest via `qwen-plus`; on-device tinyML wake trigger; HLS via OSS.

**Limitations / risks**
- *ESP32 bandwidth*: MJPEG VGA ≈ 0.5–1 MB/s; one consumer (the laptop) only — the app gets video via the laptop/backend proxy.
- *Servo brown-out*: the top hardware failure mode — solid 5 V supply + capacitor, or separate servo rail with common ground.
- *0.8B brittleness*: enforce Ollama structured outputs + temp 0 + short prompts; uncertain band exists precisely because the small model is fallible.
- *Pan abuse / oscillation*: guardrails in §6 (rate limits, max pans/event, auto-home, manual override priority, audit log).
- *Qwen cost & model drift*: verify live model IDs and prices in the Model Studio console before submission; free quota = 1M tokens **per model**, Singapore region, 90 days — enable "Free Quota Only".
- *Latency*: cloud verification adds 2–5 s — emergencies fire the local alert first (§10).
- *Licensing*: Ultralytics YOLO is AGPL-3.0 — fine for the required open-source repo; note it in the README.
- *Privacy*: ESP32 never Internet-exposed; signed short-TTL URLs only; state the data-handling story explicitly in the video (it is a scored Track-5 theme).

---

## 15. Submission Checklist (Devpost)
- [ ] Public open-source repo with a detectable **LICENSE** (visible in About).
- [ ] **Proof of Alibaba Cloud Deployment** recording (backend on ECS responding) + link to the code file calling Alibaba services.
- [ ] Architecture diagram (`sentineledge-architecture.drawio` export → PNG in README).
- [ ] ~3-minute public demo video (YouTube/Vimeo).
- [ ] Text description + explicit **Track 5** identification.
- [ ] Verify the exact deadline on the official Rules page (overview says Jul 9, 2026 2:00 pm PDT; one Alibaba post said Jul 8 — don't cut it close).

# USB Transport (USB-CDC serial)

**Goal:** drop WiFi entirely. The ESP32 connects to the laptop over its **USB cable**
and streams frames over USB-CDC serial. Everything upstream of the laptop bridge
(cloud backend T3, web/mobile app T4) stays **byte-for-byte the same**.

> This contradicts the documented architecture in `CLAUDE.md` / `PROTOCOL.md`
> ("ESP32 is a WS client over WiFi"). That was a deliberate team decision — get
> a thumbs-up from the team before deleting the WiFi layer. This doc describes
> the USB path as an alternative, not a silent replacement.

**Status (now implemented across two repos):** the T1 firmware (`usb_stream` env +
`net_serial.cpp`) is in `SentinelEdgeT1_ESP32`; the bridge, hubs, and simulator are
in `SentinelEdge_LaptopEdge/laptopedge/`, and the firmware debug viewers in the
device repo's `tools/`.

## Why this is cheap

The data path is: **camera → net layer → laptop hub → {local MJPEG :8766, backend WS forward} → app**.

- The firmware's camera/audio/health code calls a tiny net interface
  (`netSendFrame`, `netConnected`, `netLoop`, `netBegin`, `netEdgeToken`) — see
  `net_ws.h`. Swap the *implementation* from WebSocket to serial and the rest of
  the firmware is untouched.
- The bridge (`edge_bridge.py`) only ever touches the device through the `hub`
  object (`hub.latest`, `hub.connected`, `hub.health`, `hub.send_cmd`,
  `hub.request_snapshot`, `hub.fps_now`, `hub.on_health`, `hub.serve`). Give it a
  serial-backed hub with the same surface and the bridge is untouched.
- The bridge's two outputs — local MJPEG on `:8766` and the push to the backend
  `WS /api/v1/edge/stream` — are unchanged, so **T3 and T4 require no work**.

A side bonus: USB-CDC has far more bandwidth than the WiFi link the JPEG size was
tuned around (`config.h`: VGA "sat at the WiFi edge → jitter"). On USB we can run
VGA cleanly.

---

## 1. New serial wire protocol

USB serial is a raw byte stream with no message boundaries, so we frame
**line-based**, reusing the proven `cam_debug` style (`FRAME <base64>\n`). Text
framing is robust (no binary resync bugs), trivial to parse with `readline()`,
and base64's 33% overhead is irrelevant over USB.

### Uplink: device → laptop (one line per frame, `\n`-terminated)

| Prefix | Meaning | Payload |
|---|---|---|
| `V ` | video frame | base64(JPEG) |
| `S ` | snapshot | base64(JPEG) — sent once in place of the next `V` after a `snapshot` cmd |
| `H ` | health | raw JSON (same fields as today, no base64) |
| anything else | device log | printed to console, ignored by the parser |

Audio (`A `) is **deferred** — not needed for the live-view demo. Skipping it
removes the I2S mic from the critical path.

### Downlink: laptop → device (one JSON line per command, `\n`-terminated)

Keep the **exact** JSON the bridge already emits — `{"cmd":"pan","angle":120}`,
`{"cmd":"tilt","angle":..}`, `{"cmd":"snapshot"}`. The firmware's existing
`handleCommand()` parses these with `strstr`, so it works verbatim over serial.

### Critical gotcha — interleaved writes

Video is written from the camera task (core 1); health from the main loop; debug
logs from anywhere. Concurrent `Serial.write()` calls **will interleave and
corrupt a frame line**. The serial net layer must guard every line write with a
mutex (mirror `txMutex` in `net_ws.cpp`). The `V/S/H/` prefixes also let the host
discard any log line that still sneaks in.

---

## 2. Firmware changes (T1)

### New file: `firmware/src/net_serial.cpp` (+ reuse `net_ws.h` interface)

Implements the same symbols as `net_ws.cpp` so nothing else changes:

- `netBegin()` — `Serial.begin(921600)` (or keep 115200), create the TX mutex.
  No WiFi, no provisioning.
- `netConnected()` — return `true` (USB is always "up" once enumerated).
- `netSendFrame(type, payload, len, waitMs)` — take the mutex, then:
  - `FRAME_VIDEO` → write `"V "`, base64(payload), `"\n"`
  - `FRAME_SNAPSHOT` → `"S "` …
  - `FRAME_HEALTH` → `"H "` + raw bytes (already JSON) + `"\n"`
  - reuse the `cam_debug.cpp` base64 buffer pattern (`mbedtls_base64_encode`,
    PSRAM `ps_malloc`, drop frames that don't fit).
- `netLoop()` — non-blocking read of incoming serial; on each complete `\n` line
  call the existing `handleCommand()` (lift/share it from `net_ws.cpp`).
- `netEdgeToken()` — return empty (token now lives only in the bridge; see section 4).

### New PlatformIO env: `usb_stream`

```ini
[env:usb_stream]
board = seeed_xiao_esp32s3
board_build.arduino.memory_type = qio_opi
board_build.partitions = huge_app.csv   ; or default — no quirc needed, see section 5
build_flags =
    ${env.build_flags}
    -DBOARD_HAS_PSRAM
    -DBOARD_PROFILE_XIAO_S3_SENSE
    -DUSB_STREAM
    -DCORE_DEBUG_LEVEL=0      ; quiet the logs so they don't fight the frame stream
```

### `main.cpp` under `-DUSB_STREAM`

- Skip `WiFi.*`, `provisioningLoad/Run`, QR, BOOT-button re-pair.
- `servoBegin()`, `cameraTaskStart()` as today; audio off for now.
- `loop()`: call `netLoop()` (serial command pump) + `servoTick()` + the health
  emit (unchanged — it just calls `netSendFrame(FRAME_HEALTH, …)`).
- The `#if/#else` for `net_ws` vs `net_serial` is selected by `USB_STREAM`.

### Build link selection

Either `#ifdef USB_STREAM` around the `#include`/compile of `net_ws.cpp` vs
`net_serial.cpp`, or `build_src_filter` in the env to exclude `net_ws.cpp`.

Camera resolution: optionally bump `CAM_FRAME_SIZE` to `FRAMESIZE_VGA` for the
USB env (no WiFi bottleneck).

---

## 3. Receiver / bridge changes (T2)

### New file: `laptopedge/serial_hub.py` — a `DeviceHub` look-alike

Same public surface the bridge uses, backed by `pyserial` (already a dep of
`cam_serial_view.py`):

- `latest = {"jpeg": None, ...}`, `health`, `connected`, `on_health`,
  `fps_now()`, `request_snapshot(timeout)`, `send_cmd(cmd)`.
- `serve(...)` → async context manager that starts a background reader task
  (`asyncio.to_thread` around blocking `ser.readline()`, or `pyserial-asyncio`).
- Reader parses `V `/`S `/`H `:
  - `V ` → `base64decode` → `latest.update(jpeg=…)`, append to frame_times.
  - `S ` → set snapshot + `_snapshot_evt`.
  - `H ` → `json.loads` → `self.health`; call `on_health(raw)`.
  - other → log line, ignore.
- `send_cmd(cmd)` → `ser.write(json.dumps(cmd).encode()+b"\n")` (same JSON the
  firmware parses). `request_snapshot` writes `{"cmd":"snapshot"}` then waits on
  the event — identical logic to `device_hub.py`.

### `edge_bridge.py`

- Add `--serial-port COMx` (and `--serial-baud`). When set, construct
  `EdgeBridge(config, hub=SerialDeviceHub(port))` instead of the WS `DeviceHub`.
- In `run()`, the only WS-specific line is `self.hub.serve(self.config.device_port)`
  — `SerialDeviceHub.serve()` ignores the port and opens the serial reader. The
  five gathered loops (heartbeat, config, backend WS command relay, backend video
  forward, local MJPEG server) are **unchanged**.
- **Edge token:** the QR no longer carries it and the device no longer reports it.
  Provide it to the bridge directly via `--edge-token` / `SENTINELEDGE_EDGE_TOKEN`
  (already supported). `_handle_device_health`'s token-adoption path simply never
  fires — harmless.

Net effect: the bridge keeps forwarding frames to the backend and serving local
MJPEG exactly as before.

---

## 4. Backend (T3) and Frontend (T4): no changes — VERIFIED

The existing backend in `SentinelEdge-Fullstack/backend` already implements the
full contract the bridge dials. Confirmed end to end:

- `WS /api/v1/edge/stream` (`app/api/v1/edge.py`) → `receive_bytes()` per frame →
  `video_stream_broker.publish()`. Matches the bridge's `_run_backend_stream_once`
  (sends raw JPEG bytes). Bearer-authed via `get_edge_device_from_authorization`.
- `WS /api/v1/edge/ws` → commands down, `response.command_result` up. Matches
  `_run_backend_ws_once`.
- `POST /api/v1/edge/heartbeat`, `GET /api/v1/edge/agents/active` → match.
- **Frontend pulls MJPEG from** `GET /api/v1/devices/{device_id}/stream?token=<signed>`
  (`app/api/v1/devices.py`), fanned out from the broker. The browser uses a
  short-lived signed stream token, not the edge token.

The USB pivot does not touch any of this — the device→bridge hop is the only thing
that changes.

### Cloud deployment topology

The bridge does **not** deploy to the cloud — the ESP32 is USB-tethered to the
laptop, so the bridge must run on that laptop.

| Tier | Runs on | Cloud change |
|---|---|---|
| ESP32 | USB → laptop | none |
| Bridge | **stays on laptop** | point `--api-base-url` at the cloud URL |
| Backend | **deploys to cloud** | the thing you deploy (FastAPI + DB + OSS) |
| Frontend | cloud/host | points at cloud backend |

Going cloud is a config change on the bridge, not code:

```
python edge_bridge.py --serial-port COMx \
    --api-base-url https://your-backend.example.com \
    --edge-token <device_edge_token>
```

`_edge_ws_url()` already promotes `https` → `wss`, so the stream/command sockets
become `wss://…/api/v1/edge/stream` automatically. Prerequisites for the cloud
path to authenticate: (1) the device exists in the backend DB with an edge token
the bridge sends as `Authorization: Bearer …`; (2) the frontend gets its signed
stream token via its normal flow. TLS and idle-drop reconnects need no code change.

**Demo wiring decision** (this is what bit you with the blank screen): pick ONE
source for the frontend and verify it end-to-end:

- **Simplest/most reliable for a single-laptop demo:** point the frontend at the
  bridge's local `http://<laptop-ip>:8766/video.mjpg`. Watch for (a) **mixed
  content** if the page is https, (b) **wrong host** (not `localhost` from
  another device), (c) **Windows Firewall** blocking inbound `:8766`.
- **Full architecture demo:** keep the cloud relay; the bridge already pushes to
  `WS /api/v1/edge/stream`.

`http://localhost:8766/health` remains your one-shot diagnostic
(`device_connected` / `has_frame` / `fps_received`).

---

## 5. Files to remove / retire

Tiered by how committed you are to USB-only. Nothing here is required for the
pivot to *work* — it's cleanup.

### Tier A — safe to remove once USB stream is verified
- `firmware/src/net_ws.cpp`, `firmware/src/net_ws.h` → replaced by `net_serial`.
  (Or keep behind `#ifndef USB_STREAM` if you want WiFi as a fallback.)
- `firmware/src/provisioning.cpp`, `provisioning.h` → QR provisioning only exists
  to get WiFi creds + receiver IP into NVS. USB needs neither.
- `firmware/src/secrets.h`, `secrets.h.example` → WiFi creds + receiver IP.
- `tools/qr_gray_view.py` and the `qr_debug` PlatformIO env → QR-scan
  debugging, irrelevant without provisioning.

### Tier B — remove only after deleting Tier A (they reference it)
- `lib_deps`: `links2004/WebSockets` (firmware no longer dials WS) and
  `ESP32QRCodeReader` (no QR). Dropping these also lets `xiao_s3`/`usb_stream`
  fall back to the **default partition** (no more `huge_app.csv`).
- `laptopedge/simulate_device.py` → fakes a device over the WS server; the USB hub
  has no WS server. Replace with a tiny "write `V <base64>`/`H <json>` to a
  loopback serial / pty" simulator if you want host-side tests without hardware.

### Tier C — keep
- `firmware/src/cam_debug.cpp` + `tools/cam_serial_view.py` → the serial-JPEG
  reference this whole pivot is modeled on; keep as the aim/focus tool.
- `laptopedge/receive.py` → still a handy human viewer (point it at the serial hub).
- `device_hub.py` / `test_edge_bridge.py` → keep until WS is fully gone; the
  bridge logic they exercise is shared.
- `firmware/src/camera_task.cpp`, `audio_task.cpp`, `servo_ctl.cpp`,
  `boards.h`, `config.h`, `protocol.h` → all reused as-is.

### Not source — regenerable
- `firmware/.pio/` (incl. `.pio/libdeps/*`) and `.pytest_cache/` are build
  artifacts; deleting is free.

---

## 6. Build & demo order

1. **Firmware:** add `net_serial.cpp` + `usb_stream` env → `pio run -e usb_stream -t upload`.
2. **Sanity:** `python tools/cam_serial_view.py --port COMx` style check — confirm
   `V `/`H ` lines arrive (you can temporarily reuse the viewer or just `pio device monitor`).
3. **Bridge:** add `serial_hub.py` + `--serial-port` → `python edge_bridge.py --serial-port COMx --edge-token <tok>`.
4. **Diagnostic:** open `http://localhost:8766/health` → expect `device_connected:true, has_frame:true`.
5. **Local view:** open `http://localhost:8766/video.mjpg` in a browser.
6. **Frontend:** point it at the chosen source (section 4) and confirm.
7. **Commands:** trigger a pan from the app/backend → bridge writes the JSON line
   → firmware pans. Confirm via `pan` in the health line.

## 7. Risks / watch-list

- **Serial write interleaving** corrupting frames — the section 1 mutex is mandatory.
- **COM port name** differs per machine/reboot (Windows `COMx`); make it a CLI arg.
- **One reader at a time:** the serial port is exclusive — `pio device monitor`
  and the bridge can't both hold it. Close the monitor before starting the bridge.
- **Edge token** must now be passed to the bridge explicitly (section 3).
- **Single device per laptop** (one USB) — fine for the demo, but it removes the
  "any number of cameras dial in" property of the WS server. Note for the team.

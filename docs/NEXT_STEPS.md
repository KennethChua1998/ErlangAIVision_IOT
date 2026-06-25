# Device Tier — Next Steps

Roadmap for `SentinelEdge_IOT` (T1 firmware + T2 bridge) toward the hackathon
demo. Deadline ~**Jul 9 2026** (verify on the official rules page); today is
~Jun 25, so plan against **~2 weeks**.

Companion docs: [USB_PIVOT_PLAN.md](USB_PIVOT_PLAN.md) (USB transport design),
[PROTOCOL.md](PROTOCOL.md) (WiFi wire format), [SPEC.md](SPEC.md) (team spec).

## Where we are

**Done**
- USB-CDC streaming path built: firmware `usb_stream` env + `net_serial.cpp`;
  bridge `serial_hub.py` + `edge_bridge.py --serial-port`. Both build envs
  (`usb_stream`, `xiao_s3`) compile green.
- Bridge serial path verified in isolation (fake port → `:8766` MJPEG + health +
  command write). Frame-integrity guard added (rejects truncated JPEGs, logs
  `good/bad`).
- WiFi/QR path kept intact as a fallback (decision: keep for later).
- Backend (`SentinelEdge-Fullstack`) already implements the relay the bridge
  dials — the cloud chain needs no device-tier changes.
- Local test recipe documented in both repos' READMEs; dead-code cleanup done.

**Not yet validated**
- USB stream on **real hardware** end to end (the "cracked image" frame-loss
  issue was last being diagnosed — the `good/bad` numbers were never confirmed).
- Command path (pan/tilt/snapshot) over USB on hardware.
- The full chain against a **deployed** (non-localhost) backend.
- Current work is **uncommitted**; `firmware/usb_servo_test.py` shows as deleted.

---

## P0 — demo-critical (do first)

### 1. Confirm the USB stream is clean on real hardware
- Flash `pio run -e usb_stream -t upload`, run `edge_bridge.py --serial-port COMx`.
- Watch the `[serial] frames good=… bad=… (…% dropped)` line and
  `http://localhost:8766/snapshot.jpg` + `/video.mjpg`.
- **Done when:** `/video.mjpg` is smooth for ~5 min with `bad% < 5` and fps ≥ ~15.
- **If `bad%` is high:** shrink each base64 line — raise `CAM_JPEG_QUALITY`
  (smaller frame) or `CAM_FRAME_INTERVAL_MS` (fewer/sec) in
  [config.h](../firmware/src/config.h); confirm the bridge enlarged the OS RX
  buffer (`set_buffer_size`). Last resort: smaller `CAM_FRAME_SIZE`.

### 2. Validate the command path over USB
- From the app (or `POST /api/v1/devices/{id}/pan|tilt|snapshot`), confirm the
  servo moves and a snapshot returns, through the backend → bridge → firmware.
- **Done when:** app PTZ visibly moves the gimbal and `current_pan/tilt` converge
  in the health line; snapshot returns bytes.

### 3. Full chain locally (backend + app)
- Use the README "Testing the stream end to end" §3 recipe: bridge
  `--api-base-url http://localhost:8000 --edge-token …`, device shows **online**,
  app live view plays.
- **Done when:** the USB camera is visible in the Flutter live view, not just
  `:8766`.

### 4. Commit the work
- Land the USB-pivot + cleanup as commits (suggest two: "USB-CDC transport" and
  "dead-code cleanup + shared command parser").
- Decide `firmware/usb_servo_test.py`: restore (`git checkout --`) or intentionally
  drop. Don't leave it dangling.

### 5. Judge-facing video simulator (no hardware)
So a judge can see the live view without an ESP32 — and so we have a reliable
fallback if the hardware flakes during judging. **Extend, don't duplicate:** the
building blocks already exist.
- `SentinelEdge-Fullstack/scripts/stream_simulator.py` — one command, pushes JPEG
  frames straight to the backend `/edge/stream` + sends heartbeats (camera shows
  online). Today it only renders a synthetic moving box.
- `receiver/simulate_device.py` — feeds the bridge over WS from webcam/synthetic
  (exercises the device tier, but needs the bridge running too).
- **The gap:** feed a *real video file* so the demo looks like surveillance
  footage. Add `--video <file>` (loop the clip) and `--webcam` to
  `stream_simulator.py`, decode with OpenCV (already a receiver dep), re-encode
  each frame as JPEG. Ship a short sample clip in-repo as the default.
- **Recommended judge path:** the direct-to-backend simulator (one process, only
  needs `--edge-token` + `--api-base-url`). Optionally also add `--video` to
  `simulate_device.py` for a demo that shows the bridge in the loop.
- **Done when:** a judge runs one command with the device's edge token against the
  deployed backend and the app live view plays the chosen clip, camera online.

---

## P1 — reliability for a demo that won't flake

### 5. Bridge resilience to USB unplug/replug
- `SerialDeviceHub.serve()` opens the port once; if the device is unplugged,
  `ser.read` raises and the reader task dies silently. Add a reconnect loop
  (reopen the port on `SerialException`, mirror the backend loops' backoff).
- **Done when:** unplug/replug the camera and the stream resumes without
  restarting the bridge.

### 6. Cloud deployment dry-run
- Point the bridge at the **deployed** backend (`--api-base-url https://…`,
  auto-upgrades to `wss://`). Coordinate the device row + edge token with the
  backend owner.
- **Done when:** the same live view works from the deployed app, not localhost.

### 7. Offline/health behavior
- Confirm the app flips the camera to **offline** promptly when the bridge stops,
  and back to **online** on reconnect (heartbeat cadence is 2 s).

---

## P2 — later / if time allows

- **Docs reconciliation:** add the USB serial line format (`V`/`S`/`H` + JSON
  downlink) to [PROTOCOL.md](PROTOCOL.md) as a second transport, and note in the
  README that two transports exist. Right now the serial format lives only in
  USB_PIVOT_PLAN.md.
- **VGA on USB:** USB has far more headroom than WiFi — once stable, try
  `FRAMESIZE_VGA` for the `usb_stream` env for a sharper demo image.
- **Audio:** deferred on USB (live view doesn't need it). Skip for the demo
  unless the agent tier needs YAMNet input.
- **USB-only strip (Tier A in USB_PIVOT_PLAN.md):** *deferred by decision* — WiFi
  stays as a fallback. Revisit only if binary size or build complexity bites.

---

## Open decisions
- **Demo transport:** USB (current plan) — keep WiFi only as a backup, or show
  both?
- **Backend deploy:** who/when, and the target URL for the bridge.
- **`usb_servo_test.py`:** restore or drop.

## Known risks / gotchas
- **Serial throughput differs per machine** — re-check `bad%` on the actual demo
  laptop, not just the dev box.
- **Port is exclusive** — close `pio device monitor` before starting the bridge.
- **One camera per laptop** over USB (vs many dial-ins on WiFi) — fine for the
  demo, note it.
- **Repo is in OneDrive** — sync has already made a file vanish mid-session;
  commit often and watch `git status`.

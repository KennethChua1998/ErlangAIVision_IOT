# Device Tier - Next Steps

Roadmap toward the hackathon demo, spanning two repos: **SentinelEdgeT1_ESP32**
(T1 firmware, this repo) and **SentinelEdge_LaptopEdge** (T2 edge laptop bridge and
device simulator, in `laptopedge/`). Deadline is assumed to be around
**July 9, 2026**; as of **June 26, 2026**, plan against roughly two weeks.

Companion docs: [USB_TRANSPORT.md](USB_TRANSPORT.md) (USB transport design),
[PROTOCOL.md](PROTOCOL.md) (WiFi wire format), [SPEC.md](SPEC.md) (team spec).

## Where we are

**Done**
- USB-CDC streaming path is implemented: firmware `usb_stream` env +
  `net_serial.cpp` (T1); bridge `serial_hub.py` + `edge_bridge.py --serial-port`
  (T2, `laptopedge/`).
- `usb_stream` firmware compile is green.
- Bridge loopback tests pass (run from `SentinelEdge_LaptopEdge/laptopedge/`):
  - `python test_edge_bridge.py`
  - `python test_tools.py`
- Bridge serial path has frame-integrity guardrails: truncated JPEGs are rejected
  and `[serial] frames good=... bad=...` is logged.
- WiFi/QR path is kept as a fallback.
- Backend (`SentinelEdge-Fullstack`) already has the edge relay endpoints the
  bridge needs: heartbeat, active config pull, command WebSocket, and frame
  stream WebSocket.

**Not yet done / not yet validated**
- Edge laptop setup has not been finalized as a repeatable demo runbook.
- USB stream has not been validated on real ESP32 hardware end to end.
- Pan/tilt/snapshot command path has not been validated over USB on hardware.
- Full local chain has not been validated: ESP32 -> edge laptop bridge -> local
  backend -> Flutter live view.
- Full deployed chain has not been validated against a non-localhost backend.
- Judge-facing video simulator still only renders a synthetic moving box; it
  does not yet support a realistic `--video <file>` source.
- USB unplug/replug resilience is not implemented; `SerialDeviceHub.serve()` opens
  the port once and still needs reconnect handling.

---

## P0 - Demo-Critical

### 1. Set up the edge laptop runbook

This is the immediate next step. The edge laptop is T2: it owns the USB serial
connection to the ESP32 and dials outbound to the backend. Do not assume this is
already handled just because the bridge code exists.

- Pick the actual demo laptop.
- Install bridge dependencies:
  ```powershell
  cd SentinelEdge_LaptopEdge\laptopedge
  python -m pip install -r requirements.txt
  ```
- Confirm serial ports before and after plugging in the ESP32:
  ```powershell
  [System.IO.Ports.SerialPort]::GetPortNames()
  ```
- Confirm the no-hardware bridge tests still pass on that laptop:
  ```powershell
  python test_edge_bridge.py
  python test_tools.py
  ```
- Decide how the bridge will receive its device token:
  - preferred for demo: pass `--edge-token se_edge_xxx` explicitly;
  - optional: set `SENTINELEDGE_EDGE_TOKEN` in the shell.
- Decide backend target for each demo mode:
  - local: `--api-base-url http://localhost:8000`
  - deployed: `--api-base-url https://<backend-host>`
- Check Windows Firewall/network access for:
  - local preview: `http://localhost:8766/video.mjpg`
  - backend outbound WebSocket connections.
- Write down the final one-command bridge launch for the demo laptop:
  ```powershell
  python edge_bridge.py --serial-port COMx --api-base-url http://localhost:8000 --edge-token se_edge_xxx
  ```

**Done when:** a fresh shell on the demo laptop can run the bridge command, local
`:8766` health responds, and the operator knows the correct COM port, backend URL,
and edge token source.

### 2. Confirm the USB stream is clean on real hardware

- Flash the USB firmware:
  ```powershell
  cd SentinelEdgeT1_ESP32\firmware
  pio run -e usb_stream -t upload
  ```
- Run the bridge on the edge laptop:
  ```powershell
  cd SentinelEdge_LaptopEdge\laptopedge
  python edge_bridge.py --serial-port COMx
  ```
- Watch the `[serial] frames good=... bad=... (...% dropped)` line.
- Check:
  - `http://localhost:8766/health`
  - `http://localhost:8766/snapshot.jpg`
  - `http://localhost:8766/video.mjpg`

**Done when:** `/video.mjpg` is smooth for about 5 minutes with `bad% < 5` and
fps >= about 15.

**If `bad%` is high:** shrink each base64 line by raising
`CAM_JPEG_QUALITY` or increasing `CAM_FRAME_INTERVAL_MS` in
[config.h](../firmware/src/config.h). Last resort: reduce `CAM_FRAME_SIZE`.

### 3. Validate command path over USB

- Start backend + app locally.
- Run the edge bridge with backend auth:
  ```powershell
  python edge_bridge.py --serial-port COMx --api-base-url http://localhost:8000 --edge-token se_edge_xxx
  ```
- From the app or API, test:
  - `POST /api/v1/devices/{id}/pan`
  - `POST /api/v1/devices/{id}/tilt`
  - `POST /api/v1/devices/{id}/snapshot`

**Done when:** app PTZ visibly moves the gimbal, `current_pan/current_tilt`
converge in health, and snapshot returns image bytes.

### 4. Validate full local chain

- Run backend locally.
- Run Flutter app against the local backend.
- Run bridge with `--api-base-url http://localhost:8000 --edge-token ...`.

**Done when:** the USB camera is visible in the Flutter live view, not only in
the bridge's `:8766` local preview.

### 5. Build judge-facing video simulator

This is the fallback if hardware flakes and a way for judges to see live video
without an ESP32.

- Extend `SentinelEdge-Fullstack/scripts/stream_simulator.py`.
- Add:
  - `--video <file>`: loop a realistic clip;
  - `--webcam`: stream from laptop webcam;
  - keep current synthetic mode as fallback.
- Decode with OpenCV if available, re-encode each frame as JPEG, and push to the
  existing `/api/v1/edge/stream` WebSocket.
- Ship or document one short sample clip for demo use.

**Done when:** one command with `--edge-token` and backend URL marks the camera
online and the app live view plays realistic video.

---

## P1 - Demo Reliability

### 6. Add USB unplug/replug recovery

- Update `SerialDeviceHub.serve()` to reopen the serial port after
  `serial.SerialException` or read failures.
- Use a small backoff loop similar to the backend reconnect loops.
- Preserve frame counters and health behavior across reconnects.

**Done when:** unplugging and replugging the ESP32 resumes the stream without
restarting the bridge.

### 7. Cloud deployment dry-run

- Coordinate with the backend owner for:
  - deployed backend URL;
  - registered device row;
  - raw edge token for that device.
- Run:
  ```powershell
  python edge_bridge.py --serial-port COMx --api-base-url https://<backend-host> --edge-token se_edge_xxx
  ```

**Done when:** the deployed app live view works through the cloud backend, not
only through localhost.

### 8. Offline/online health behavior

- Stop the bridge and confirm the app marks the camera offline promptly.
- Restart the bridge and confirm the app marks it online again.
- Check that heartbeat cadence and `last_seen` update as expected.

---

## P2 - Later / If Time Allows

- **Docs reconciliation:** add the USB serial line format (`V`/`S`/`H` + JSON
  downlink) to [PROTOCOL.md](PROTOCOL.md) as a second transport. Right now the
  serial format lives mainly in [USB_TRANSPORT.md](USB_TRANSPORT.md).
- **VGA on USB:** once USB is stable, try `FRAMESIZE_VGA` for the `usb_stream`
  env for a sharper demo image.
- **Audio:** deferred on USB. Skip unless the agent tier needs YAMNet input for
  the judged demo.
- **USB-only strip:** deferred. WiFi stays as a fallback unless binary size or
  build complexity becomes a real blocker.

---

## Open Decisions

- Which laptop is the final edge laptop?
- Which COM port does the ESP32 use on that laptop?
- Will the judged demo use local backend, deployed backend, or both?
- Who owns the device registration and edge token handoff?
- Is USB the only shown transport, or is WiFi kept as a visible backup?
- What realistic sample video should the simulator use?

## Known Risks / Gotchas

- **Edge laptop setup is part of the product.** If T2 is not repeatable, the demo
  is not ready even if firmware compiles.
- **Serial throughput differs per machine.** Re-check `bad%` on the actual demo
  laptop.
- **Port is exclusive.** Close `pio device monitor` before starting the bridge.
- **COM port names can change.** Re-check after unplug/replug or reboot.
- **One camera per laptop over USB.** Fine for the demo, but note the limitation.
- **USB does not scale T1; WiFi WebSocket is what makes it scale.** USB is faster
  and more reliable for a single camera on one laptop, so it is the right call for
  the demo. It does not survive contact with a real deployment. Every USB camera is
  physically tethered to its host by a cable. Picture this in a mall: covering the
  space means one impractically long cable per camera, and several edge points turn
  into a tangle of spaghetti cabling. WiFi WebSocket is the transport that scales,
  because cameras dial in wirelessly from anywhere in range and many can connect to
  one receiver at once. Keep the WiFi WebSocket path alive for that reason, even
  though USB wins the single-laptop demo. Do not delete it as "dead code."
- **Repo is in OneDrive.** Commit often and watch `git status`.

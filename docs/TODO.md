# Device Tier (T1) — Firmware TODO

Firmware roadmap for the SentinelEdge device tier (ESP32-S3). The laptop edge tier —
the bridge and the AI pipeline — has its own roadmap in the sibling
**SentinelEdge_LaptopEdge** repo (`docs/TODO.md`).

Companion docs: [USB_TRANSPORT.md](USB_TRANSPORT.md) (USB transport design),
[PROTOCOL.md](PROTOCOL.md) (wire format), [WIRING.md](WIRING.md) (bring-up),
[SPEC.md](SPEC.md) (team spec).

## Where we are

**Done**
- WiFi WebSocket transport (`net_ws.cpp`, default `xiao_s3` env) and USB-CDC
  transport (`net_serial.cpp`, `usb_stream` env). Both compile green.
- Shared command parser (`command_parse.cpp`): pan / tilt / pan_delta / snapshot.
- QR provisioning (`provisioning.cpp`) for the WiFi path; `cam_debug` / `qr_debug`
  serial viewers in `tools/`.
- Removed the dead `USB_SERVO_DEBUG` calibration path.

**Not yet validated on hardware**
- `usb_stream` has not been run on a real ESP32 end to end.
- Pan / tilt / snapshot actuation has not been validated over USB on hardware.
- WiFi/QR provisioning has not been re-validated since the repo split.

## Firmware tasks

### 1. Validate the USB stream on real hardware
- Flash: `cd firmware && pio run -e usb_stream -t upload`.
- Run the bridge from the T2 repo (see `SentinelEdge_LaptopEdge/docs/TODO.md`) and
  watch the `[serial] frames good=... bad=... (...% dropped)` line.
- **Done when:** `/video.mjpg` is smooth for ~5 minutes with `bad% < 5` and fps >= ~15.
- **If `bad%` is high:** raise `CAM_JPEG_QUALITY` or `CAM_FRAME_INTERVAL_MS` in
  [config.h](../firmware/src/config.h); last resort, reduce `CAM_FRAME_SIZE`.

### 2. Validate actuation
- Trigger pan / tilt / snapshot from the app or bridge. Confirm the gimbal moves,
  `pan` / `tilt` converge in the health frame, and a snapshot returns image bytes.

### 3. Re-validate WiFi/QR provisioning
- First boot with no NVS config scans the app's pairing QR, saves to NVS, and reboots
  into stream mode; holding BOOT at reset re-pairs.

## Later / if time allows
- **VGA on USB:** once USB is stable, try `FRAMESIZE_VGA` for the `usb_stream` env for
  a sharper image — USB has the bandwidth headroom WiFi lacks.
- **Audio:** deferred on USB. The mic stays on the WiFi path unless the edge tier needs
  YAMNet audio over USB, in which case add an `A <base64-pcm>` line type to `net_serial`.
- **USB-only strip:** deferred. WiFi stays as a fallback (see the scaling note). Only
  strip the WiFi/QR stack if binary size or build complexity becomes a real blocker.
- **Docs reconciliation:** add the USB serial line format (`V`/`S`/`H`) to
  [PROTOCOL.md](PROTOCOL.md) as a second transport; it currently lives in
  [USB_TRANSPORT.md](USB_TRANSPORT.md).

## Known risks / gotchas
- **Serial throughput differs per machine.** Re-check `bad%` on the actual demo laptop.
- **Port is exclusive.** Close `pio device monitor` before starting the bridge.
- **COM port names can change.** Re-check after unplug/replug or reboot.
- **One camera per laptop over USB.** Fine for the demo, but note the limitation.
- **USB does not scale T1; WiFi WebSocket is what makes it scale.** USB is faster and
  more reliable for a single camera on one laptop, so it is the right call for the demo.
  It does not survive contact with a real deployment. Every USB camera is physically
  tethered to its host by a cable. Picture this in a mall: covering the space means one
  impractically long cable per camera, and several edge points turn into a tangle of
  spaghetti cabling. WiFi WebSocket is the transport that scales, because cameras dial
  in wirelessly from anywhere in range and many can connect to one receiver at once.
  Keep the WiFi WebSocket path alive for that reason, even though USB wins the
  single-laptop demo. Do not delete it as "dead code."
- **Repo is in OneDrive.** Commit often and watch `git status`.

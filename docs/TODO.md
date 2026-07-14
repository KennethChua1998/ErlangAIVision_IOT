# Submission Readiness Checklist

Last updated: 2026-07-14

## Completed repository preparation

- [x] Add the MIT open-source license with Littlebois Team copyright.
- [x] Rewrite the README for an EdgeAgent judge-first review.
- [x] Reconcile the system specification, protocol, wiring, USB, and simulation docs with current firmware.
- [x] Add links to the LaptopEdge and Fullstack repositories.
- [x] Remove obsolete architecture, repository-name, and simulator-path claims from public docs.
- [x] Add explicit placeholders for the final demo GIF and labelled wiring photo.

## Must complete

- [ ] Validate final XIAO build with both servos over the chosen demo transport.
- [ ] Test pan, tilt, relative movement, snapshot, reconnect, and power stability.
- [ ] Add `docs/assets/iot-camera-demo.gif` and `docs/assets/iot-camera-wiring.jpg`.
- [ ] Record the [judge walkthrough](SPEC.md) and Alibaba Cloud ECI/RDS/OSS proof.
- [ ] Confirm no credentials, tokens, private faces, or recordings are committed.
- [ ] Align product/team names and cross-links across all three repositories.

## Release checks

- [x] `pio run -e xiao_s3`
- [x] `pio run -e usb_stream`
- [x] `pio run -e wokwi`
- [x] Run `git diff --check` and scan public docs for known stale claims.
- [ ] Confirm Wi-Fi and USB health/media/control in LaptopEdge.
- [ ] Demonstrate cloud-disconnected local behavior.
- [ ] Review third-party licenses and asset attribution.

## Optional

- [ ] USB audio, automated protocol tests, hardware-in-loop smoke script.
- [ ] Enclosure/bracket sources, bill of materials, and release binaries.
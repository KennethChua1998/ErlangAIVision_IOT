# Submission Readiness Checklist

## Must complete

- [ ] Validate final XIAO build with both servos over the chosen demo transport.
- [ ] Test pan, tilt, relative movement, snapshot, reconnect, and power stability.
- [ ] Add `docs/assets/iot-camera-demo.gif` and `docs/assets/iot-camera-wiring.jpg`.
- [ ] Record the [judge walkthrough](SPEC.md) and Alibaba Cloud ECI/RDS/OSS proof.
- [ ] Confirm no credentials, tokens, private faces, or recordings are committed.
- [ ] Align product/team names and cross-links across all three repositories.

## Release checks

- [ ] `pio run -e xiao_s3`
- [ ] `pio run -e usb_stream`
- [ ] `pio run -e wokwi`
- [ ] Confirm Wi-Fi and USB health/media/control in LaptopEdge.
- [ ] Demonstrate cloud-disconnected local behavior.
- [ ] Review third-party licenses and asset attribution.

## Optional

- [ ] USB audio, automated protocol tests, hardware-in-loop smoke script.
- [ ] Enclosure/bracket sources, bill of materials, and release binaries.
# USB-CDC Transport

USB-CDC is an as-built alternative first hop for tethered or Wi-Fi-constrained use. LaptopEdge inference, Qwen routing, backend, and UI remain unchanged.

~~~powershell
cd firmware
pio run -e usb_stream
~~~

Device records are newline-delimited: `V <base64-jpeg>`, `S <base64-jpeg>`, and `H <json>`. Host commands are newline-delimited JSON for pan, pan_delta, tilt, tilt_delta, and snapshot. Parsers must handle partial reads, malformed lines, reconnects, and extra health fields.

| Capability | Wi-Fi | USB |
|---|---:|---:|
| video/snapshot/health/commands | yes | yes |
| microphone audio | yes | no |
| QR/NVS network provisioning | yes | no |
| untethered multi-camera placement | yes | no |

USB is deterministic for demos but one tether per camera limits scale. LaptopEdge remains responsible for upstream auth, ownership, command limits, and audit.

Verification: build, observe health, decode video, send pan/tilt/delta/snapshot, confirm positions and snapshot, then unplug/replug and confirm recovery.
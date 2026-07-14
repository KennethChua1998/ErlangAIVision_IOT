# Wiring and Power

## XIAO ESP32-S3 Sense

| Function | Label | GPIO | Notes |
|---|---:|---:|---|
| Pan signal | D1 | 2 | 0–180° |
| Tilt signal | D3 | 4 | 60–140°, inverted |
| Servo power | 5 V rail | — | never use 3V3 |
| Ground | GND | — | common with servo supply |

> Add a labelled photo at `docs/assets/iot-camera-wiring.jpg`.

Use a regulated 5 V supply with margin for both servo spikes (2 A is a useful target), common ground, and at least 470 µF near the servos. A separate servo supply is fine with common ground.

Before mounting: power with horns detached, confirm neutral, attach without binding, test limits slowly, and reduce limits in `firmware/include/config.h` if needed. Brown-outs, camera failures during motion, or USB disconnects usually mean weak power/grounding.

Alternative-board pins differ; `firmware/src/boards.h` is authoritative.

## Bring-up

- Seat the camera ribbon and Sense board.
- Confirm pan GPIO2/D1 and tilt GPIO4/D3.
- Confirm 5 V servo rail, common ground, and capacitor.
- Build `pio run -e xiao_s3` from `firmware/`.
- Check serial camera/microphone initialization and receiver connection.
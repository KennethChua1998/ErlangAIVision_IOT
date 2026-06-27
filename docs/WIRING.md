# Wiring & Bring-up

All GPIO numbers below are **raw GPIO numbers** — the firmware builds with `-DBOARD_USES_HW_GPIO_NUMBERS` on the Nano so Arduino APIs, `esp_camera`, and the I2S driver all share one numbering.

**Primary board: Profile C (XIAO ESP32-S3 Sense)** — Profiles A and B are fallbacks.

## Profile A (fallback) — Arduino Nano ESP32 + OV2640 breakout

| OV2640 | Nano label | GPIO | | OV2640 | Nano label | GPIO |
|---|---|---|---|---|---|---|
| XCLK | D2 | 5 | | D2 (Y4) | D8 | 17 |
| PCLK | D3 | 6 | | D3 (Y5) | D9 | 18 |
| VSYNC | D4 | 7 | | D4 (Y6) | D10 | 21 |
| HREF | D5 | 8 | | D5 (Y7) | D11 | 38 |
| D0 (Y2) | D6 | 9 | | D6 (Y8) | D12 | 47 |
| D1 (Y3) | D7 | 10 | | D7 (Y9) | A3 | 4 |
| SIOD | A4 (SDA) | 11 | | SIOC | A5 (SCL) | 12 |
| PWDN | → GND | — | | RESET | → 3V3 via 10 kΩ | — |

INMP441: SCK→A0 (GPIO1), WS→A1 (GPIO2), SD→A6 (GPIO13), L/R→GND, VDD→3V3.
SG90 servo: signal→A7 (GPIO14), power from **VBUS 5 V** with a ≥470 µF cap across servo 5V/GND — never from 3V3. Common ground with the board.
A2 (GPIO3) is a strapping pin — deliberately left unused.

Camera wiring rules: jumpers **< 10 cm**, run extra GND wires alongside PCLK and XCLK. If frames arrive corrupted (banding, `JPEG malformed` on the receiver), drop `XCLK_HZ` to 10 MHz in `config.h` — costs fps, not correctness.

## Profile B (fallback) — AI-Thinker ESP32-CAM

Camera is socketed (fixed AI-Thinker pin map, already in `boards.h`). Free pins assume **no SD card inserted**:

| Function | GPIO | Notes |
|---|---|---|
| INMP441 SCK | 14 | mic runs on `I2S_NUM_1` (camera owns I2S0 on classic ESP32) |
| INMP441 WS | 15 | |
| INMP441 SD | 2 | strapping pin — if flashing fails, disconnect this wire during upload |
| SG90 signal | 13 | avoid GPIO12 (strapping, flash voltage) |
| Status LED | 33 | onboard red, active-low; GPIO4 is the bright flash LED, unused |
| UART0 | 1 / 3 | reserved for the USB-TTL adapter |

Flashing: USB-TTL TX→U0R, RX→U0T, GPIO0→GND while pressing RST to enter the bootloader; remove the strap and reset to run.

## Profile C (primary) — Seeed XIAO ESP32-S3 Sense

Board reference: https://wiki.seeedstudio.com/xiao_esp32s3_getting_started/

Camera (OV2640 on the Sense expansion board) and PDM mic are **onboard — zero wiring**. Pins are fixed in `boards.h` (camera: XCLK=10, SIOD=40, SIOC=39, D0–D7=15/17/18/16/14/12/11/48, VSYNC=38, HREF=47, PCLK=13; mic: PDM CLK=42, DATA=41).

| Function | XIAO label | GPIO | Notes |
|---|---|---|---|
| SG90 signal | D0 | 1 | servo from 5V rail + ≥470 µF cap, common ground |
| Status LED | onboard | 21 | active-low user LED |

Build with `pio run -e xiao_s3`. The PDM mic delivers 16-bit samples directly (no gain shift needed).

## Power

Camera streaming + WiFi TX bursts draw 300–400 mA with sharp spikes; the servo adds more. Weak USB ports brown-out and cause mysterious reboots — use a **5 V ≥ 1.5 A** wall charger or powered hub. If the board resets when the servo moves, give the servo its own 5 V supply (common ground).

## Bring-up order

1. **Hello board** — flash, check serial: `psramFound()` true, PSRAM ≈ 8 MB (Nano) / 4 MB (ESP32-CAM). 0 means a broken env — stop and fix.
2. **WiFi + WS** — health lines appear in the edge-tier receiver (SentinelEdge_LaptopEdge); `a`/`d` pan commands log on serial; kill and restart the receiver to confirm reconnect.
3. **Audio only** — clap test; ticking = chunk loss, constant offset/quiet = tune `AUDIO_GAIN_SHIFT` in `config.h` (I2S mics only — the XIAO's PDM mic needs no shift).
4. **Camera only** — init must log OV2640 detected. Start at `XCLK_HZ=10000000` (~12 fps), then raise to 20 MHz (~25 fps). `cam_hal: EV-VSYNC-OVF` = overrun → lower quality/fps.
5. **Combined** — target ≥20 fps QVGA, zero audio underruns over 5 min. Glass-to-glass latency: film a millisecond stopwatch on the laptop screen, compare displayed vs captured time (expect 150–300 ms).
6. **Controls + soak** — pan/snapshot under full load, 30 min run, watch heap in health lines and reconnect on AP toggle.

## Known failure modes

- Camera init error `0x105` / `0x20004`: SCCB (SIOD/SIOC) wiring, or PWDN not grounded.
- Boot loop only when camera attached: something landed on a strapping pin (GPIO0/3/45/46 on S3) — the Profile A map avoids them, check the wiring.
- Audio buzz: missing L/R→GND, or servo sharing a noisy ground path.
- Gray/green banding or partial frames: PCLK signal integrity → shorter wires, more grounds, 10 MHz XCLK.

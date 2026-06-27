# Simulating Without Hardware

Two ways to develop and demo before the boards/camera/mic arrive. They are complementary:

| Method | What runs | What you can test |
|---|---|---|
| **Wokwi emulator** | the **real C++ firmware**, compiled by PlatformIO | WiFi + WebSocket connect/reconnect, wire protocol, health heartbeat, pan commands moving a **visible virtual servo**, LED states, command parsing |
| **Python device simulator** | a protocol stand-in on the laptop | full **video + audio** streams (webcam/mic or synthetic), so the receiver and the team's YOLO/YAMNet/Qwen edge tier get realistic media |

Wokwi has no OV2640 or INMP441 models — it doesn't emulate the I2S or LCD_CAM peripherals at all (initializing them hangs the chip), so the `wokwi` env builds with `-DWOKWI_EMULATION`, which skips camera/mic init entirely. Health lines correctly report `cam:0, mic:0`. Use the Python simulator when you need actual frames/audio flowing.

## Wokwi (C++ firmware emulation)

One-time setup:
1. Install the **Wokwi Simulator** extension in VS Code (`wokwi.wokwi-vscode`).
2. Get a free license: `F1` → `Wokwi: Request a new License` (signs in via wokwi.com, community tier is free).

Each run:
1. Point the firmware at Wokwi's virtual network — in `firmware/src/secrets.h`:
   ```cpp
   #define WIFI_SSID "Wokwi-GUEST"
   #define WIFI_PASS ""
   #define WS_HOST   "host.wokwi.internal"   // resolves to your machine from inside the emulator
   #define WS_PORT   8765
   #define WS_PATH   "/"
   ```
2. Build the emulation target: `pio run -e wokwi` (from `firmware/`).
3. Start the receiver from the SentinelEdge_LaptopEdge repo (the edge tier): `python laptopedge/receive.py`.
4. `F1` → `Wokwi: Start Simulator` (it picks up `firmware/wokwi.toml` + `diagram.json`).

Expected: serial monitor shows boot + WiFi connect, the receiver prints `device connected` and 1 Hz health lines (`cam:0, mic:...` — no camera model, that's correct), and pressing `a`/`d` in the receiver window rotates the servo in the Wokwi diagram. Kill and restart the receiver to watch the firmware's reconnect logic.

The `wokwi` env builds the **XIAO S3 Sense pin profile** (our board) on a generic ESP32-S3 devkit board definition — same code paths; the virtual servo sits on GPIO1 to match.

## Python device simulator

The Python device simulator now lives in the **SentinelEdge_LaptopEdge** repo
(`laptopedge/simulate_device.py`), next to the receiver it feeds:

```
cd laptopedge
python simulate_device.py                    # webcam + mic
python simulate_device.py --synthetic --tone # no devices needed at all
python simulate_device.py --video demo_videos/family_living_room_footage.mp4 --loop-video
```

Speaks byte-for-byte the firmware protocol (same header, frame types, command JSON, 25 fps QVGA JPEG, 20 ms PCM chunks, firmware-style reconnect and servo slew). In `--synthetic` mode the scene is wider than the frame and pan commands visibly shift the view, mimicking the physical servo pan.

## Why not QEMU?

Espressif's QEMU fork emulates the ESP32 core but has no camera/mic peripherals either, and networking setup is significantly more friction than Wokwi for no added coverage. Not worth hackathon time.

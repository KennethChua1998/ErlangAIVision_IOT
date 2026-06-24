#pragma once

#define USB_SERVO_DEBUG 0  // 1 = USB servo calibration only; disables WiFi/camera/audio

// drop to 10000000 if frames corrupt over jumper wires (Nano hand-wiring)
#define XCLK_HZ            20000000
#define CAM_FRAME_SIZE     FRAMESIZE_CIF   // 400x296: smoothness sweet spot. VGA(640x480) sat at the WiFi edge -> jitter
#define CAM_JPEG_QUALITY   12         // 0(best)-63(worst); was 16. Lower = sharper + larger frame
#define CAM_FB_COUNT       2          // >=2 so GRAB_LATEST double-buffers: sensor DMAs frame N+1 while N is sent
#define CAM_FRAME_INTERVAL_MS 33      // ~30 fps cap; stale frames are dropped under contention

// sensor tuning applied post-init (see cameraTaskStart). A/B these for image quality.
#define CAM_GAINCEILING    GAINCEILING_4X  // higher = brighter low-light, more noise (2X..128X)
#define CAM_VFLIP          0          // 1 to flip vertically (depends on how the module is mounted)
#define CAM_HMIRROR        0          // 1 to mirror horizontally

#define NET_VIDEO_SEND_WAIT_MS 0      // never wait behind audio/health; drop stale live frames
#define NET_AUDIO_SEND_WAIT_MS 2
#define NET_HEALTH_SEND_WAIT_MS 25

#define AUDIO_SAMPLE_RATE  16000
#define AUDIO_CHUNK_SAMPLES 320      // 20 ms
// INMP441 24-bit MSB-aligned in 32-bit slot; >>11 ≈ 32x gain — raise toward 14 if clipping
#define AUDIO_GAIN_SHIFT   11

#define HEALTH_PERIOD_MS   1000
#define SERVO_HOME_DEG     90
#define SERVO_PAN_MIN_DEG  0
#define SERVO_PAN_MAX_DEG  180
#define SERVO_TILT_MIN_DEG 60
#define SERVO_TILT_MAX_DEG 140
#define SERVO_STEP_DEG     2         // per 20 ms tick
#define SERVO_TILT_INVERT  1         // 1 = reverse Y-axis direction (servo mounted inverted); logical angle unchanged

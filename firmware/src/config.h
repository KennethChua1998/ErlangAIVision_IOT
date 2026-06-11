#pragma once

// drop to 10000000 if frames corrupt over jumper wires (Nano hand-wiring)
#define XCLK_HZ            20000000
#define CAM_FRAME_SIZE     FRAMESIZE_QVGA
#define CAM_JPEG_QUALITY   12
#define CAM_FB_COUNT       2

#define AUDIO_SAMPLE_RATE  16000
#define AUDIO_CHUNK_SAMPLES 320      // 20 ms
// INMP441 24-bit MSB-aligned in 32-bit slot; >>11 ≈ 32x gain — raise toward 14 if clipping
#define AUDIO_GAIN_SHIFT   11

#define HEALTH_PERIOD_MS   1000
#define SERVO_HOME_DEG     90
#define SERVO_STEP_DEG     2         // per 20 ms tick

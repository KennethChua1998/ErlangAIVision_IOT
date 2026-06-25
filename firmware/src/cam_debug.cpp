#include "cam_debug.h"
#include <Arduino.h>
#include "esp_camera.h"
#include "boards.h"
#include "config.h"
#include "mbedtls/base64.h"

// One frame per line: "FRAME <base64-jpeg>\n". Host: receiver/cam_serial_view.py.
// VGA JPEG base64 can run larger than QVGA, so size the buffer generously; an
// encode that won't fit just returns nonzero and we skip the frame (no crash).
static const size_t B64_CAP = 96 * 1024;
static uint8_t *b64buf = nullptr;

static bool initJpegCamera() {
  camera_config_t c = {};
  c.ledc_channel = LEDC_CHANNEL_0;
  c.ledc_timer = LEDC_TIMER_0;
  c.pin_pwdn = CAM_PIN_PWDN;
  c.pin_reset = CAM_PIN_RESET;
  c.pin_xclk = CAM_PIN_XCLK;
  c.pin_sccb_sda = CAM_PIN_SIOD;
  c.pin_sccb_scl = CAM_PIN_SIOC;
  c.pin_d7 = CAM_PIN_D7;
  c.pin_d6 = CAM_PIN_D6;
  c.pin_d5 = CAM_PIN_D5;
  c.pin_d4 = CAM_PIN_D4;
  c.pin_d3 = CAM_PIN_D3;
  c.pin_d2 = CAM_PIN_D2;
  c.pin_d1 = CAM_PIN_D1;
  c.pin_d0 = CAM_PIN_D0;
  c.pin_vsync = CAM_PIN_VSYNC;
  c.pin_href = CAM_PIN_HREF;
  c.pin_pclk = CAM_PIN_PCLK;
  c.xclk_freq_hz = XCLK_HZ;
  c.pixel_format = PIXFORMAT_JPEG;
  // Match the QR scanner's VGA frame (provisioning.cpp) so the debug view shows
  // the same detail quirc gets to decode -- QVGA hid focus/distance problems
  // that only bite at the resolution the scanner actually runs.
  c.frame_size = FRAMESIZE_VGA;
  c.jpeg_quality = 12;
  c.fb_count = psramFound() ? 2 : 1;
  c.fb_location = psramFound() ? CAMERA_FB_IN_PSRAM : CAMERA_FB_IN_DRAM;
  c.grab_mode = CAMERA_GRAB_LATEST;
  if (esp_camera_init(&c) != ESP_OK) return false;

  // Without these the image blows out to white. Mirror the QR provisioning
  // scanner's tuning (provisioning.cpp) exactly, so the debug view reflects what
  // quirc actually receives -- if a QR reads cleanly here it should pair.
  sensor_t *s = esp_camera_sensor_get();
  if (s) {
    s->set_gainceiling(s, GAINCEILING_8X);  // matches provisioning (brighter than streaming's CAM_GAINCEILING)
    s->set_contrast(s, 2);                  // crisper black/white edges for quirc
    s->set_vflip(s, CAM_VFLIP);
    s->set_hmirror(s, CAM_HMIRROR);
    s->set_whitebal(s, 1);       // auto white balance
    s->set_exposure_ctrl(s, 1);  // auto exposure (AEC)
    s->set_gain_ctrl(s, 1);      // auto gain (AGC)
  }
  return true;
}

void cameraDebugRun() {
  Serial.println("=== CAMERA DEBUG STREAM ===");
  if (!initJpegCamera()) {
    Serial.println("[camdbg] camera init failed - reseat the camera module");
    while (true) delay(1000);
  }
  b64buf = (uint8_t *)(psramFound() ? ps_malloc(B64_CAP) : malloc(B64_CAP));
  if (!b64buf) {
    Serial.println("[camdbg] out of memory");
    while (true) delay(1000);
  }
  Serial.println("[camdbg] streaming VGA JPEG - run: python receiver/cam_serial_view.py --port <COMx>");

  // Auto-exposure/white-balance needs several frames to settle; the first ones
  // come out blown white. Discard them so the viewer opens on a usable image.
  for (int i = 0; i < 10; i++) {
    camera_fb_t *warm = esp_camera_fb_get();
    if (warm) esp_camera_fb_return(warm);
    delay(100);
  }

  for (;;) {
    camera_fb_t *fb = esp_camera_fb_get();
    if (fb) {
      size_t olen = 0;
      if (fb->len > 0 &&
          mbedtls_base64_encode(b64buf, B64_CAP, &olen, fb->buf, fb->len) == 0) {
        Serial.print("FRAME ");
        Serial.write(b64buf, olen);
        Serial.print("\n");
      }
      esp_camera_fb_return(fb);
    }
    delay(150);  // ~6 fps; plenty for aiming/focus
  }
}

#include "camera_task.h"
#include <Arduino.h>
#include "esp_camera.h"
#include "boards.h"
#include "config.h"
#include "protocol.h"
#include "net_ws.h"

static volatile bool snapPending = false;
static volatile bool camOk = false;
static volatile uint32_t fpsCount = 0;

static void cameraTask(void *) {
  TickType_t lastWake = xTaskGetTickCount();
  for (;;) {
    camera_fb_t *fb = esp_camera_fb_get();
    if (!fb) {
      vTaskDelay(pdMS_TO_TICKS(100));
      lastWake = xTaskGetTickCount();
      continue;
    }
    uint8_t type = FRAME_VIDEO;
    if (snapPending) {
      type = FRAME_SNAPSHOT;
      snapPending = false;
    }
    if (netSendFrame(type, fb->buf, fb->len, NET_VIDEO_SEND_WAIT_MS)) fpsCount++;
    esp_camera_fb_return(fb);
    if (!netConnected()) {
      vTaskDelay(pdMS_TO_TICKS(50));
      lastWake = xTaskGetTickCount();
    } else if (CAM_FRAME_INTERVAL_MS > 0) {
      // period cap, not additive delay: if encode+send already filled the
      // interval, this returns immediately and we run at link speed.
      vTaskDelayUntil(&lastWake, pdMS_TO_TICKS(CAM_FRAME_INTERVAL_MS));
    }
  }
}

void cameraTaskStart() {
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
  c.frame_size = CAM_FRAME_SIZE;
  c.jpeg_quality = CAM_JPEG_QUALITY;
  c.fb_count = CAM_FB_COUNT;
  c.fb_location = psramFound() ? CAMERA_FB_IN_PSRAM : CAMERA_FB_IN_DRAM;
  c.grab_mode = CAMERA_GRAB_LATEST;

  esp_err_t err = esp_camera_init(&c);
  if (err != ESP_OK) {
    log_e("camera init failed 0x%x - streaming audio/health only", err);
    return;
  }
  sensor_t *s = esp_camera_sensor_get();
  if (s) {
    s->set_gainceiling(s, CAM_GAINCEILING);
    s->set_vflip(s, CAM_VFLIP);
    s->set_hmirror(s, CAM_HMIRROR);
    s->set_whitebal(s, 1);    // auto white balance
    s->set_exposure_ctrl(s, 1);  // AEC
    s->set_gain_ctrl(s, 1);   // AGC
  }

  camOk = true;
  xTaskCreatePinnedToCore(cameraTask, "cam", 6144, nullptr, 5, nullptr, 1);
}

void cameraRequestSnapshot() { snapPending = true; }

bool cameraOk() { return camOk; }

uint32_t cameraTakeFpsCount() {
  uint32_t n = fpsCount;
  fpsCount = 0;
  return n;
}

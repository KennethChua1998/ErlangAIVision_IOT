#include "provisioning.h"
#include <Preferences.h>
#include <ArduinoJson.h>
#include "esp_camera.h"
#include "quirc/quirc.h"
#include "boards.h"
#include "config.h"  // CAM_VFLIP / CAM_HMIRROR sensor-orientation defaults
#if defined(QR_DEBUG_STREAM)
#include "mbedtls/base64.h"
#endif

static const char *NVS_NS = "sentinel";
static const framesize_t QR_FRAME_SIZE = FRAMESIZE_QVGA;

static Preferences prefs;
static quirc_code qrCodeScratch;
static quirc_data qrDataScratch;
static char qrPayloadScratch[1024];

#if defined(QR_DEBUG_STREAM)
static const size_t QR_B64_CAP = 128 * 1024;
static uint8_t *qrB64Buf = nullptr;
#endif

bool provisioningLoad(ProvisionConfig &cfg) {
  prefs.begin(NVS_NS, true);
  cfg.ssid = prefs.getString("ssid", "");
  cfg.pass = prefs.getString("pass", "");
  cfg.host = prefs.getString("host", "");
  cfg.path = prefs.getString("path", "/");
  cfg.port = prefs.getUShort("port", 8765);
  cfg.edgeToken = prefs.getString("edge_token", "");
  prefs.end();
  return cfg.ssid.length() > 0 && cfg.host.length() > 0;
}

void provisioningClear() {
  prefs.begin(NVS_NS, false);
  prefs.clear();
  prefs.end();
}

static bool saveFromPayload(const char *payload) {
  JsonDocument doc;
  DeserializationError err = deserializeJson(doc, payload);
  if (err) {
    Serial.printf("[prov] not JSON: %s\n", err.c_str());
    return false;
  }
  const char *ssid = doc["s"] | "";
  const char *host = doc["h"] | "";
  if (!ssid[0] || !host[0]) {
    Serial.println("[prov] ignored: not a SentinelEdge pairing QR");
    return false;
  }
  prefs.begin(NVS_NS, false);
  prefs.putString("ssid", ssid);
  prefs.putString("pass", doc["p"] | "");
  prefs.putString("host", host);
  prefs.putString("path", doc["path"] | "/");
  prefs.putUShort("port", (uint16_t)(doc["o"] | 8765));
  const char *edgeToken = doc["t"] | doc["edge_token"] | "";
  prefs.putString("edge_token", edgeToken);
  prefs.end();
  Serial.printf("[prov] saved: ssid=%s host=%s port=%u\n", ssid, host, (unsigned)(doc["o"] | 8765));
  return true;
}

static void applyQrSensorTuning() {
  sensor_t *s = esp_camera_sensor_get();
  if (!s) {
    Serial.println("[qr] sensor unavailable after camera init");
    return;
  }

  Serial.printf("[qr] sensor PID=0x%04x VER=0x%02x MID=0x%02x%02x\n",
                s->id.PID, s->id.VER, s->id.MIDH, s->id.MIDL);

  if (s->id.PID == OV3660_PID) {
    Serial.println("[qr] OV3660 detected - applying Seeed tuning");
    s->set_vflip(s, 1);
    s->set_brightness(s, 1);
    s->set_saturation(s, -2);
  } else {
    Serial.println("[qr] non-OV3660 sensor - applying generic QR tuning");
    s->set_vflip(s, CAM_VFLIP);
  }

  s->set_hmirror(s, CAM_HMIRROR);
  s->set_whitebal(s, 1);
  s->set_exposure_ctrl(s, 1);
  s->set_gain_ctrl(s, 1);
  s->set_gainceiling(s, GAINCEILING_8X);
  s->set_contrast(s, 2);
}

static bool initQrCamera() {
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
  c.pixel_format = PIXFORMAT_GRAYSCALE;
  c.frame_size = QR_FRAME_SIZE;
  c.jpeg_quality = 12;
  c.fb_count = 1;
  c.fb_location = psramFound() ? CAMERA_FB_IN_PSRAM : CAMERA_FB_IN_DRAM;
  c.grab_mode = CAMERA_GRAB_LATEST;

  esp_err_t err = esp_camera_init(&c);
  if (err != ESP_OK) {
    Serial.printf("[qr] camera init failed 0x%x\n", err);
    return false;
  }

  applyQrSensorTuning();

  // Let AEC/AGC/AWB settle before quirc starts looking for finder patterns.
  for (int i = 0; i < 12; i++) {
    camera_fb_t *warm = esp_camera_fb_get();
    if (warm) esp_camera_fb_return(warm);
    delay(100);
  }

  return true;
}

static void frameStats(camera_fb_t *fb, uint8_t &minVal, uint8_t &maxVal, uint8_t &meanVal) {
  const size_t pixelCount = (size_t)fb->width * (size_t)fb->height;
  uint32_t sum = 0;
  minVal = 255;
  maxVal = 0;
  for (size_t i = 0; i < pixelCount; i++) {
    uint8_t v = fb->buf[i];
    if (v < minVal) minVal = v;
    if (v > maxVal) maxVal = v;
    sum += v;
  }
  meanVal = pixelCount ? (uint8_t)(sum / pixelCount) : 0;
}

static int loadFrameIntoQuirc(quirc *q, camera_fb_t *fb) {
  if (!fb || fb->width <= 0 || fb->height <= 0) return -1;
  const size_t pixelCount = (size_t)fb->width * (size_t)fb->height;
  if (fb->format != PIXFORMAT_GRAYSCALE) {
    Serial.printf("[qr] unsupported frame format=%d len=%u w=%u h=%u\n", (int)fb->format, (unsigned)fb->len, fb->width, fb->height);
    return -1;
  }
  if (fb->len < pixelCount) {
    Serial.printf("[qr] short grayscale frame len=%u expected=%u\n", (unsigned)fb->len, (unsigned)pixelCount);
    return -1;
  }
  if (quirc_resize(q, fb->width, fb->height) < 0) {
    Serial.println("[qr] quirc resize failed");
    return -1;
  }

  uint8_t *image = quirc_begin(q, nullptr, nullptr);
  memcpy(image, fb->buf, pixelCount);
  quirc_end(q);
  return quirc_count(q);
}

static bool decodeLoadedQr(quirc *q, int count, char *payload, size_t payloadCap) {
  if (count <= 0) return false;
  for (int i = 0; i < count; i++) {
    quirc_extract(q, i, &qrCodeScratch);
    quirc_decode_error_t err = quirc_decode(&qrCodeScratch, &qrDataScratch);
    if (err) {
      Serial.printf("[qr] QR seen but decode failed: %s\n", quirc_strerror(err));
      continue;
    }
    size_t n = min((size_t)qrDataScratch.payload_len, payloadCap - 1);
    memcpy(payload, qrDataScratch.payload, n);
    payload[n] = 0;
    return true;
  }
  return false;
}

void provisioningRun() {
  Serial.println("=== QR PROVISIONING ===");
  Serial.println("Open the SentinelEdge app -> Add camera, and hold the pairing QR to the lens.");

  if (!psramFound()) {
    Serial.println("[prov] CAMERA SETUP FAILED (no PSRAM). Rebooting in 5s...");
    delay(5000);
    ESP.restart();
  }
  if (!initQrCamera()) {
    Serial.println("[prov] CAMERA SETUP FAILED (camera init). Reseat the camera, rebooting in 5s...");
    delay(5000);
    ESP.restart();
  }

  quirc *q = quirc_new();
  if (!q) {
    Serial.println("[prov] quirc allocation failed, rebooting in 5s...");
    delay(5000);
    ESP.restart();
  }

  Serial.println("[prov] camera ready - scanning for QR...");

  uint32_t lastTick = 0;
  uint32_t lastDetail = 0;
  bool loggedFrame = false;
  for (;;) {
    camera_fb_t *fb = esp_camera_fb_get();
    if (fb) {
      int count = loadFrameIntoQuirc(q, fb);
      if (!loggedFrame || millis() - lastDetail >= 5000) {
        loggedFrame = true;
        lastDetail = millis();
        uint8_t minVal = 0, maxVal = 0, meanVal = 0;
        frameStats(fb, minVal, maxVal, meanVal);
        Serial.printf("[prov] frame format=%d w=%u h=%u len=%u gray[min=%u max=%u mean=%u] quirc_count=%d\n",
                      (int)fb->format, fb->width, fb->height, (unsigned)fb->len, minVal, maxVal, meanVal, count);
      }
      esp_camera_fb_return(fb);
      if (decodeLoadedQr(q, count, qrPayloadScratch, sizeof(qrPayloadScratch))) {
        Serial.printf("[prov] QR read (%u bytes): %.64s\n", (unsigned)strlen(qrPayloadScratch), qrPayloadScratch);
        if (saveFromPayload(qrPayloadScratch)) {
          Serial.println("[prov] paired - rebooting into stream mode...");
          delay(800);
          ESP.restart();
        }
      }
    } else {
      Serial.println("[prov] camera capture failed");
      delay(100);
    }

    uint32_t now = millis();
    if (now - lastTick >= 3000) {
      lastTick = now;
      Serial.println("[prov] scanning... hold the QR ~15-25cm from the lens, bright and steady");
    }
    delay(20);
  }
}

#if defined(QR_DEBUG_STREAM)
void provisioningQrDebugRun() {
  Serial.println("=== QR GRAYSCALE DEBUG STREAM ===");
  if (!initQrCamera()) {
    Serial.println("[qrdbg] camera init failed - reseat the camera module");
    while (true) delay(1000);
  }

  quirc *q = quirc_new();
  if (!q) {
    Serial.println("[qrdbg] quirc allocation failed");
    while (true) delay(1000);
  }

  qrB64Buf = (uint8_t *)(psramFound() ? ps_malloc(QR_B64_CAP) : malloc(QR_B64_CAP));
  if (!qrB64Buf) {
    Serial.println("[qrdbg] out of memory for base64 buffer");
    while (true) delay(1000);
  }

  Serial.println("[qrdbg] streaming QVGA grayscale - run: python receiver/qr_gray_view.py --port <COMx>");

  for (;;) {
    camera_fb_t *fb = esp_camera_fb_get();
    if (fb) {
      int count = loadFrameIntoQuirc(q, fb);
      uint8_t minVal = 0, maxVal = 0, meanVal = 0;
      frameStats(fb, minVal, maxVal, meanVal);

      if (decodeLoadedQr(q, count, qrPayloadScratch, sizeof(qrPayloadScratch))) {
        Serial.printf("[qrdbg] QR read (%u bytes): %.64s\n", (unsigned)strlen(qrPayloadScratch), qrPayloadScratch);
      }

      size_t olen = 0;
      const size_t pixelCount = (size_t)fb->width * (size_t)fb->height;
      if (fb->format == PIXFORMAT_GRAYSCALE && fb->len >= pixelCount &&
          mbedtls_base64_encode(qrB64Buf, QR_B64_CAP, &olen, fb->buf, pixelCount) == 0) {
        Serial.printf("QFRAME %u %u %u %u %u %d ", fb->width, fb->height, minVal, maxVal, meanVal, count);
        Serial.write(qrB64Buf, olen);
        Serial.print("\n");
      }
      esp_camera_fb_return(fb);
    } else {
      Serial.println("[qrdbg] camera capture failed");
    }
    delay(200);
  }
}
#endif

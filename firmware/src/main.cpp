#include <Arduino.h>
#include <WiFi.h>
#include "boards.h"
#include "config.h"
#include "protocol.h"
#include "net_ws.h"
#include "camera_task.h"
#include "audio_task.h"
#include "servo_ctl.h"
#include "provisioning.h"
#include "cam_debug.h"

static void ledSet(bool on) {
  digitalWrite(STATUS_LED_PIN, STATUS_LED_ACTIVE_LOW ? !on : on);
}

void setup() {
  Serial.begin(115200);
  pinMode(STATUS_LED_PIN, OUTPUT);
  ledSet(false);
  delay(500);
  Serial.printf("SentinelEdge T1 boot - psram: %u bytes\n", ESP.getPsramSize());

#if defined(CAM_DEBUG_STREAM)
  cameraDebugRun();  // never returns: USB-serial JPEG camera viewer
#endif
#if defined(QR_DEBUG_STREAM)
  provisioningQrDebugRun();  // never returns: USB-serial quirc input viewer
#endif

  servoBegin();
#if defined(USB_STREAM)
  // USB-CDC streaming path: no WiFi, no provisioning, no QR, no audio. The
  // camera task streams JPEG frames over USB serial via net_serial.cpp.
  WiFi.mode(WIFI_OFF);
  netBegin();
  ledSet(true);
  cameraTaskStart();
#else
#if !defined(WOKWI_EMULATION)
  // Hold the BOOT button (GPIO0) at reset to re-pair; otherwise a first boot
  // with no saved Wi-Fi/host enters QR provisioning (scans the app's pairing
  // QR with the camera, saves to NVS, and reboots). Wokwi has no camera, so it
  // always uses secrets.h.
  pinMode(0, INPUT_PULLUP);
  if (digitalRead(0) == LOW) {
    Serial.println("[boot] BOOT button held - clearing saved config");
    provisioningClear();
  }
  ProvisionConfig provCfg;
  if (!provisioningLoad(provCfg)) {
    provisioningRun();  // never returns; reboots after a successful scan
  }
#endif
  netBegin();
#if defined(WOKWI_EMULATION)
  Serial.println("WOKWI_EMULATION: camera/mic disabled (peripherals not emulated)");
#else
  audioTaskStart();
  cameraTaskStart();
#endif
#endif
}

void loop() {
  static uint32_t lastHealth = 0, lastBlink = 0;
  static bool blink = false;
  uint32_t now = millis();

  netLoop();

  // Servo slew is driven by a dedicated esp_timer (see servoBegin), not from here,
  // so its 20 ms cadence is immune to camera/streaming load on core 1.

  if (now - lastHealth >= HEALTH_PERIOD_MS) {
    lastHealth = now;
    char js[384];
    const String &edgeToken = netEdgeToken();
    int n = edgeToken.length() > 0
        ? snprintf(js, sizeof(js),
            "{\"rssi\":%d,\"fps\":%lu,\"uptime\":%lu,\"pan\":%d,\"tilt\":%d,\"heap\":%lu,\"psram\":%lu,\"cam\":%d,\"mic\":%d,\"edge_token\":\"%s\"}",
            WiFi.RSSI(), (unsigned long)cameraTakeFpsCount(), (unsigned long)(now / 1000),
            servoPanAngle(), servoTiltAngle(), (unsigned long)ESP.getFreeHeap(), (unsigned long)ESP.getFreePsram(),
            (int)cameraOk(), (int)audioOk(), edgeToken.c_str())
        : snprintf(js, sizeof(js),
            "{\"rssi\":%d,\"fps\":%lu,\"uptime\":%lu,\"pan\":%d,\"tilt\":%d,\"heap\":%lu,\"psram\":%lu,\"cam\":%d,\"mic\":%d}",
            WiFi.RSSI(), (unsigned long)cameraTakeFpsCount(), (unsigned long)(now / 1000),
            servoPanAngle(), servoTiltAngle(), (unsigned long)ESP.getFreeHeap(), (unsigned long)ESP.getFreePsram(),
            (int)cameraOk(), (int)audioOk());
    netSendFrame(FRAME_HEALTH, (const uint8_t *)js, n, NET_HEALTH_SEND_WAIT_MS);
  }

#if defined(USB_STREAM)
  // USB is always up once enumerated; keep the LED solid.
  (void)lastBlink; (void)blink;
  ledSet(true);
#else
  // LED: fast blink = WiFi connecting, slow blink = WS down, solid = streaming
  if (WiFi.status() != WL_CONNECTED) {
    if (now - lastBlink >= 100) { lastBlink = now; blink = !blink; ledSet(blink); }
  } else if (!netConnected()) {
    if (now - lastBlink >= 500) { lastBlink = now; blink = !blink; ledSet(blink); }
  } else {
    ledSet(true);
  }
#endif

  delay(1);
}


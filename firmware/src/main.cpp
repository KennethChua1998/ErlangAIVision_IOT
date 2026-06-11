#include <Arduino.h>
#include <WiFi.h>
#include "boards.h"
#include "config.h"
#include "protocol.h"
#include "net_ws.h"
#include "camera_task.h"
#include "audio_task.h"
#include "servo_ctl.h"

static void ledSet(bool on) {
  digitalWrite(STATUS_LED_PIN, STATUS_LED_ACTIVE_LOW ? !on : on);
}

void setup() {
  Serial.begin(115200);
  pinMode(STATUS_LED_PIN, OUTPUT);
  ledSet(false);
  delay(500);
  Serial.printf("SentinelEdge T1 boot - psram: %u bytes\n", ESP.getPsramSize());

  servoBegin();
  netBegin();
#if defined(WOKWI_EMULATION)
  Serial.println("WOKWI_EMULATION: camera/mic disabled (peripherals not emulated)");
#else
  audioTaskStart();
  cameraTaskStart();
#endif
}

void loop() {
  static uint32_t lastServo = 0, lastHealth = 0, lastBlink = 0;
  static bool blink = false;
  uint32_t now = millis();

  netLoop();

  if (now - lastServo >= 20) {
    lastServo = now;
    servoTick();
  }

  if (now - lastHealth >= HEALTH_PERIOD_MS) {
    lastHealth = now;
    char js[192];
    int n = snprintf(js, sizeof(js),
        "{\"rssi\":%d,\"fps\":%lu,\"uptime\":%lu,\"pan\":%d,\"heap\":%lu,\"psram\":%lu,\"cam\":%d,\"mic\":%d}",
        WiFi.RSSI(), (unsigned long)cameraTakeFpsCount(), (unsigned long)(now / 1000),
        servoAngle(), (unsigned long)ESP.getFreeHeap(), (unsigned long)ESP.getFreePsram(),
        (int)cameraOk(), (int)audioOk());
    netSendFrame(FRAME_HEALTH, (const uint8_t *)js, n);
  }

  // LED: fast blink = WiFi connecting, slow blink = WS down, solid = streaming
  if (WiFi.status() != WL_CONNECTED) {
    if (now - lastBlink >= 100) { lastBlink = now; blink = !blink; ledSet(blink); }
  } else if (!netConnected()) {
    if (now - lastBlink >= 500) { lastBlink = now; blink = !blink; ledSet(blink); }
  } else {
    ledSet(true);
  }

  delay(1);
}

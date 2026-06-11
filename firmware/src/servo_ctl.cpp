#include "servo_ctl.h"
#include <Arduino.h>
#include "boards.h"
#include "config.h"

// LEDC channel 2: esp_camera uses channel 0 / timer 0 for XCLK
#define SERVO_LEDC_CH 2

static int targetDeg = SERVO_HOME_DEG;
static int currentDeg = SERVO_HOME_DEG;

static void writeDeg(int deg) {
  uint32_t us = 500 + (uint32_t)deg * 1900 / 180;  // 500-2400 us
  ledcWrite(SERVO_LEDC_CH, us * 16383 / 20000);
}

void servoBegin() {
  ledcSetup(SERVO_LEDC_CH, 50, 14);  // ESP32-S3 LEDC max is 14-bit
  ledcAttachPin(SERVO_PIN, SERVO_LEDC_CH);
  writeDeg(currentDeg);
}

void servoSetTarget(int deg) { targetDeg = constrain(deg, 0, 180); }

void servoNudge(int delta) { servoSetTarget(targetDeg + delta); }

void servoTick() {
  if (currentDeg == targetDeg) return;
  int d = targetDeg - currentDeg;
  int step = d > 0 ? min(d, SERVO_STEP_DEG) : max(d, -SERVO_STEP_DEG);
  currentDeg += step;
  writeDeg(currentDeg);
}

int servoAngle() { return currentDeg; }

#include "servo_ctl.h"
#include <Arduino.h>
#include <esp_timer.h>
#include "boards.h"
#include "config.h"

// LEDC channel 0 / timer 0 is used by esp_camera for XCLK.
#define SERVO_X_LEDC_CH 2
#define SERVO_Y_LEDC_CH 3

static int panTargetDeg = SERVO_HOME_DEG;
static int panCurrentDeg = SERVO_HOME_DEG;
static int tiltTargetDeg = SERVO_HOME_DEG;
static int tiltCurrentDeg = SERVO_HOME_DEG;

// Drive the slew from a dedicated esp_timer (runs in the high-priority esp_timer
// task, not loop()), so a 20 ms tick is guaranteed even when the camera task
// saturates core 1. Targets are plain 32-bit ints set from the command handler;
// a torn read just yields the old-or-new target, both valid -> no lock needed.
static esp_timer_handle_t servoTimer = nullptr;
static void servoTimerCb(void *) { servoTick(); }

static void writeDeg(uint8_t channel, int deg) {
  uint32_t us = 500 + (uint32_t)deg * 1900 / 180;  // 500-2400 us
  ledcWrite(channel, us * 16383 / 20000);
}

static void stepToward(int &current, int target, uint8_t channel, bool invert) {
  if (current == target) return;
  int d = target - current;
  int step = d > 0 ? min(d, SERVO_STEP_DEG) : max(d, -SERVO_STEP_DEG);
  current += step;
  writeDeg(channel, invert ? 180 - current : current);
}

void servoBegin() {
  ledcSetup(SERVO_X_LEDC_CH, 50, 14);  // ESP32-S3 LEDC max is 14-bit
  ledcSetup(SERVO_Y_LEDC_CH, 50, 14);
  ledcAttachPin(SERVO_X_PIN, SERVO_X_LEDC_CH);
  ledcAttachPin(SERVO_Y_PIN, SERVO_Y_LEDC_CH);
  writeDeg(SERVO_X_LEDC_CH, panCurrentDeg);
  writeDeg(SERVO_Y_LEDC_CH, SERVO_TILT_INVERT ? 180 - tiltCurrentDeg : tiltCurrentDeg);

  esp_timer_create_args_t targs = {};
  targs.callback = &servoTimerCb;
  targs.name = "servo";
  if (esp_timer_create(&targs, &servoTimer) == ESP_OK) {
    esp_timer_start_periodic(servoTimer, 20000);  // 20 ms == SERVO_STEP_DEG/tick
  }
}

void servoSetPanTarget(int deg) { panTargetDeg = constrain(deg, SERVO_PAN_MIN_DEG, SERVO_PAN_MAX_DEG); }

void servoSetTiltTarget(int deg) { tiltTargetDeg = constrain(deg, SERVO_TILT_MIN_DEG, SERVO_TILT_MAX_DEG); }

void servoNudgePan(int delta) { servoSetPanTarget(panTargetDeg + delta); }

void servoNudgeTilt(int delta) { servoSetTiltTarget(tiltTargetDeg + delta); }

void servoTick() {
  stepToward(panCurrentDeg, panTargetDeg, SERVO_X_LEDC_CH, false);
  stepToward(tiltCurrentDeg, tiltTargetDeg, SERVO_Y_LEDC_CH, SERVO_TILT_INVERT);
}

int servoPanAngle() { return panCurrentDeg; }

int servoTiltAngle() { return tiltCurrentDeg; }
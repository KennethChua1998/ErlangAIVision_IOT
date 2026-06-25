#include "command_parse.h"
#include <string.h>
#include <stdlib.h>
#include "servo_ctl.h"
#include "camera_task.h"

void deviceHandleCommand(const char *msg) {
  if (strstr(msg, "pan_delta")) {
    const char *p = strstr(msg, "delta");
    if (p && (p = strchr(p, ':'))) servoNudgePan(atoi(p + 1));
  } else if (strstr(msg, "pan")) {
    const char *p = strstr(msg, "angle");
    if (p && (p = strchr(p, ':'))) servoSetPanTarget(atoi(p + 1));
  } else if (strstr(msg, "tilt_delta")) {
    const char *p = strstr(msg, "delta");
    if (p && (p = strchr(p, ':'))) servoNudgeTilt(atoi(p + 1));
  } else if (strstr(msg, "tilt")) {
    const char *p = strstr(msg, "angle");
    if (p && (p = strchr(p, ':'))) servoSetTiltTarget(atoi(p + 1));
  } else if (strstr(msg, "snapshot")) {
    cameraRequestSnapshot();
  }
}

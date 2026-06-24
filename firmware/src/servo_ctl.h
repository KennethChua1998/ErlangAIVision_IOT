#pragma once

void servoBegin();
void servoSetTarget(int deg);
void servoNudge(int delta);
void servoSetPanTarget(int deg);
void servoSetTiltTarget(int deg);
void servoNudgePan(int delta);
void servoNudgeTilt(int delta);
void servoTick();  // call every ~20 ms; slew-limits toward target
int servoAngle();
int servoPanAngle();
int servoTiltAngle();
int servoPanTargetAngle();
int servoTiltTargetAngle();
#pragma once

void servoBegin();
void servoSetPanTarget(int deg);
void servoSetTiltTarget(int deg);
void servoNudgePan(int delta);
void servoNudgeTilt(int delta);
void servoTick();  // call every ~20 ms; slew-limits toward target
int servoPanAngle();
int servoTiltAngle();
int servoPanTargetAngle();
int servoTiltTargetAngle();
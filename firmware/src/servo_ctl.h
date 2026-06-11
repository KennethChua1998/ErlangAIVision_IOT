#pragma once

void servoBegin();
void servoSetTarget(int deg);
void servoNudge(int delta);
void servoTick();  // call every ~20 ms; slew-limits toward target
int servoAngle();

#pragma once

void servoBegin();
void servoSetTarget(int deg);
void servoTick();  // call every ~20 ms; slew-limits toward target
int servoAngle();

#pragma once
#include <stdint.h>

void cameraTaskStart();
void cameraRequestSnapshot();
bool cameraOk();
uint32_t cameraTakeFpsCount();

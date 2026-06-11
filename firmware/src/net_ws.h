#pragma once
#include <stdint.h>
#include <stddef.h>

void netBegin();
void netLoop();
bool netConnected();
bool netSendFrame(uint8_t type, const uint8_t *payload, size_t len);

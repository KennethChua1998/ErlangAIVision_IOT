#pragma once
#include <stdint.h>
#include <stddef.h>
#include <Arduino.h>

void netBegin();
void netLoop();
bool netConnected();
const String &netEdgeToken();
// waitMs = how long to block for the tx mutex before giving up. Video passes 0
// (drop stale frames, never queue); audio/health pass small budgets. See config.h.
bool netSendFrame(uint8_t type, const uint8_t *payload, size_t len, uint32_t waitMs);

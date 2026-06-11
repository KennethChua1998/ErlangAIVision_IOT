// uplink: [1B type][4B uint32 LE timestamp_ms][payload]; downlink: text JSON commands
#pragma once
#include <stdint.h>
#include <string.h>

#define FRAME_VIDEO    0x01
#define FRAME_AUDIO    0x02
#define FRAME_HEALTH   0x03
#define FRAME_SNAPSHOT 0x04

#define PROTO_HEADER_LEN 5

inline void protoWriteHeader(uint8_t *buf, uint8_t type, uint32_t ts_ms) {
  buf[0] = type;
  memcpy(buf + 1, &ts_ms, 4);
}

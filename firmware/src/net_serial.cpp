// USB-CDC transport: implements the net_ws.h interface over the USB serial link
// instead of a WiFi WebSocket. Selected by -DUSB_STREAM (see platformio.ini env
// usb_stream); net_ws.cpp compiles to nothing under that flag. See
// docs/USB_PIVOT_PLAN.md for the wire format.
//
// Uplink lines (one per frame, '\n'-terminated):
//   "V <base64-jpeg>"  video      "S <base64-jpeg>"  snapshot      "H <json>"  health
// Downlink: JSON command lines, identical to the WS path ({"cmd":"pan","angle":N}).
#ifdef USB_STREAM

#include "net_ws.h"
#include <Arduino.h>
#include "protocol.h"
#include "command_parse.h"
#include "mbedtls/base64.h"

// Frames are written from the camera task (core 1) and health from the main
// loop; the mutex stops their Serial writes from interleaving mid-line.
static SemaphoreHandle_t txMutex;

// base64 of a VGA JPEG is larger than the raw frame; size generously and drop
// (never split) any frame that won't fit -- same policy as cam_debug.cpp.
static const size_t B64_CAP = 96 * 1024;
static uint8_t *b64buf = nullptr;

static const String emptyToken;

static char cmdLine[128];
static size_t cmdLen = 0;

void netBegin() {
  txMutex = xSemaphoreCreateMutex();
  b64buf = (uint8_t *)(psramFound() ? ps_malloc(B64_CAP) : malloc(B64_CAP));
  Serial.println("[net_serial] USB-CDC stream ready");
}

void netLoop() {
  // Drain any pending command bytes; assemble '\n'-terminated lines.
  while (Serial.available()) {
    char c = (char)Serial.read();
    if (c == '\r') continue;
    if (c == '\n') {
      cmdLine[cmdLen] = 0;
      if (cmdLen) deviceHandleCommand(cmdLine);
      cmdLen = 0;
    } else if (cmdLen < sizeof(cmdLine) - 1) {
      cmdLine[cmdLen++] = c;
    } else {
      cmdLen = 0;  // overflow -- drop the runaway line rather than misparse
    }
  }
}

bool netConnected() { return true; }  // USB is "up" the moment it enumerates

const String &netEdgeToken() { return emptyToken; }  // token lives in the bridge now

bool netSendFrame(uint8_t type, const uint8_t *payload, size_t len, uint32_t waitMs) {
  if (xSemaphoreTake(txMutex, pdMS_TO_TICKS(waitMs)) != pdTRUE) return false;
  bool ok = false;
  if (type == FRAME_VIDEO || type == FRAME_SNAPSHOT) {
    size_t olen = 0;
    if (len > 0 && b64buf &&
        mbedtls_base64_encode(b64buf, B64_CAP, &olen, payload, len) == 0) {
      Serial.print(type == FRAME_SNAPSHOT ? "S " : "V ");
      Serial.write(b64buf, olen);
      Serial.print('\n');
      ok = true;
    }
  } else if (type == FRAME_HEALTH) {
    Serial.print("H ");
    Serial.write(payload, len);
    Serial.print('\n');
    ok = true;
  }
  // FRAME_AUDIO is intentionally dropped: audio is not carried over USB (see plan).
  xSemaphoreGive(txMutex);
  return ok;
}

#endif  // USB_STREAM

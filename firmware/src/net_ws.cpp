// WiFi WebSocket transport. Compiled out when -DUSB_STREAM selects the USB-CDC
// transport in net_serial.cpp instead (see docs/USB_PIVOT_PLAN.md).
#ifndef USB_STREAM

#include "net_ws.h"
#include <Arduino.h>
#include <WiFi.h>
#include <WebSocketsClient.h>
#include "protocol.h"
#include "provisioning.h"
#include "command_parse.h"

#if __has_include("secrets.h")
#include "secrets.h"
#else
#warning "secrets.h not found - building with secrets.h.example placeholders"
#include "secrets.h.example"
#endif

static WebSocketsClient ws;
static SemaphoreHandle_t txMutex;
static volatile bool wsUp = false;
static bool wsStarted = false;

// Resolved at netBegin: QR-provisioned config from NVS, or secrets.h defaults.
static ProvisionConfig netCfg;

// staging buffer: header + payload must be one contiguous sendBIN call
static uint8_t *staging = nullptr;
static size_t stagingSize = 0;
static void printWifiScan() {
  Serial.println("[net] scanning wifi for configured ssid...");
  int count = WiFi.scanNetworks(false, true);
  bool found = false;
  for (int i = 0; i < count; ++i) {
    if (WiFi.SSID(i) == netCfg.ssid) {
      found = true;
      Serial.printf("[net] found ssid channel=%d rssi=%d auth=%d bssid=%s\n",
          WiFi.channel(i), WiFi.RSSI(i), (int)WiFi.encryptionType(i), WiFi.BSSIDstr(i).c_str());
    }
  }
  if (!found) {
    Serial.printf("[net] ssid not found: %s\n", netCfg.ssid.c_str());
  }
  WiFi.scanDelete();
}

static void onWsEvent(WStype_t type, uint8_t *payload, size_t len) {
  switch (type) {
    case WStype_CONNECTED:
      wsUp = true;
      Serial.printf("[net] ws connected to %s:%d - streaming\n", netCfg.host.c_str(), netCfg.port);
      break;
    case WStype_DISCONNECTED:
      if (wsUp) Serial.println("[net] ws disconnected - retrying");
      wsUp = false;
      break;
    case WStype_TEXT: {
      char buf[128];
      size_t n = len < sizeof(buf) - 1 ? len : sizeof(buf) - 1;
      memcpy(buf, payload, n);
      buf[n] = 0;
      deviceHandleCommand(buf);
      break;
    }
    default:
      break;
  }
}

void netBegin() {
  txMutex = xSemaphoreCreateMutex();

  // Prefer QR-provisioned config from NVS; fall back to secrets.h defaults so
  // hand-flashed builds (and Wokwi) keep working.
  if (!provisioningLoad(netCfg)) {
    netCfg = {WIFI_SSID, WIFI_PASS, WS_HOST, WS_PATH, (uint16_t)WS_PORT};
    Serial.println("[net] no provisioned config - using secrets.h defaults");
  }

  stagingSize = 96 * 1024;   // headroom for busy VGA JPEG frames; oversized frames are dropped, not split
  staging = (uint8_t *)(psramFound() ? ps_malloc(stagingSize) : nullptr);
  if (!staging) {
    stagingSize = 24 * 1024;
    staging = (uint8_t *)malloc(stagingSize);
  }

  Serial.printf("[net] wifi: %s  ws target: %s:%d\n", netCfg.ssid.c_str(), netCfg.host.c_str(), netCfg.port);
  WiFi.persistent(false);
  WiFi.mode(WIFI_STA);
  WiFi.setSleep(false);  // WIFI_PS_NONE - latency over power
  WiFi.setTxPower(WIFI_POWER_19_5dBm);  // max TX power: fewer retransmits = less stream jitter
  printWifiScan();
  WiFi.begin(netCfg.ssid.c_str(), netCfg.pass.c_str());
  ws.onEvent(onWsEvent);
  ws.setReconnectInterval(1000);
  ws.enableHeartbeat(15000, 3000, 2);
}

void netLoop() {
  static uint32_t lastWifiKick = 0;
  static bool wifiWasUp = false;
  bool wifiUp = WiFi.status() == WL_CONNECTED;

  if (wifiUp && !wifiWasUp) {
    Serial.printf("[net] wifi up, ip %s, connecting ws %s:%d\n", WiFi.localIP().toString().c_str(), netCfg.host.c_str(), netCfg.port);
    if (xSemaphoreTake(txMutex, pdMS_TO_TICKS(100)) == pdTRUE) {
      ws.begin(netCfg.host.c_str(), netCfg.port, netCfg.path.c_str());
      wsStarted = true;
      xSemaphoreGive(txMutex);
    }
  } else if (!wifiUp && wifiWasUp) {
    Serial.println("[net] wifi down - ws paused");
    wsUp = false;
    wsStarted = false;
  }
  wifiWasUp = wifiUp;

  if (!wifiUp && millis() - lastWifiKick > 5000) {
    lastWifiKick = millis();
    WiFi.reconnect();
  }

  if (wifiUp && wsStarted && xSemaphoreTake(txMutex, pdMS_TO_TICKS(20)) == pdTRUE) {
    ws.loop();
    xSemaphoreGive(txMutex);
  }
}
bool netConnected() { return wsUp; }
const String &netEdgeToken() { return netCfg.edgeToken; }

bool netSendFrame(uint8_t type, const uint8_t *payload, size_t len, uint32_t waitMs) {
  if (!wsUp || !staging || len + PROTO_HEADER_LEN > stagingSize) return false;
  if (xSemaphoreTake(txMutex, pdMS_TO_TICKS(waitMs)) != pdTRUE) return false;
  bool ok = false;
  if (wsUp) {
    protoWriteHeader(staging, type, millis());
    memcpy(staging + PROTO_HEADER_LEN, payload, len);
    ok = ws.sendBIN(staging, len + PROTO_HEADER_LEN);
  }
  xSemaphoreGive(txMutex);
  return ok;
}

#endif  // USB_STREAM

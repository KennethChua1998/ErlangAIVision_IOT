#pragma once
#include <Arduino.h>

// Runtime device configuration, provisioned over a QR code and persisted in NVS.
// Falls back to secrets.h compile-time defaults when nothing is stored.
struct ProvisionConfig {
  String ssid;
  String pass;
  String host;   // receiver/edge-bridge laptop IP (WS server)
  String path;   // WS path, usually "/"
  uint16_t port; // WS port, usually 8765
  String edgeToken; // Backend edge token, QR-provisioned for bridge auto-auth
};

// Load stored config. Returns true when a usable config (ssid + host) exists.
bool provisioningLoad(ProvisionConfig &cfg);

// Wipe stored config (forces provisioning on next boot).
void provisioningClear();

// Enter QR provisioning: scan the SentinelEdge pairing QR with the camera,
// persist the decoded config to NVS, and reboot. Never returns.
void provisioningRun();

// Debug-only: stream the exact grayscale frames used by the QR decoder over USB
// serial, with quirc diagnostics. Built only when -DQR_DEBUG_STREAM is set.
void provisioningQrDebugRun();


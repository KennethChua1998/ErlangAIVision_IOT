#pragma once

// Shared device command parser used by both transports (net_ws.cpp over WiFi,
// net_serial.cpp over USB-CDC). Tolerant substring matching over the JSON
// command line so no full JSON parser is needed. A new command is added here
// once and both transports pick it up.
void deviceHandleCommand(const char *msg);

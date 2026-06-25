#pragma once

// Debug-only: stream JPEG frames over USB serial so a host viewer can show
// exactly what the camera sees (focus/lighting/aim for QR provisioning).
// Built only when -DCAM_DEBUG_STREAM is set (the `cam_debug` PlatformIO env).
// Never returns.
void cameraDebugRun();

#pragma once
#include <driver/i2s.h>

#if defined(BOARD_PROFILE_NANO_ESP32)

#define CAM_PIN_PWDN   -1
#define CAM_PIN_RESET  -1
#define CAM_PIN_XCLK    5
#define CAM_PIN_SIOD   11
#define CAM_PIN_SIOC   12
#define CAM_PIN_D7      4
#define CAM_PIN_D6     47
#define CAM_PIN_D5     38
#define CAM_PIN_D4     21
#define CAM_PIN_D3     18
#define CAM_PIN_D2     17
#define CAM_PIN_D1     10
#define CAM_PIN_D0      9
#define CAM_PIN_VSYNC   7
#define CAM_PIN_HREF    8
#define CAM_PIN_PCLK    6

#define MIC_I2S_PORT   I2S_NUM_0
#define MIC_PIN_SCK     1
#define MIC_PIN_WS      2
#define MIC_PIN_SD     13

#define SERVO_X_PIN    14
#define SERVO_Y_PIN    15
#define SERVO_PIN      SERVO_X_PIN
#define STATUS_LED_PIN 48
#define STATUS_LED_ACTIVE_LOW 0

#elif defined(BOARD_PROFILE_XIAO_S3_SENSE)

#define CAM_PIN_PWDN   -1
#define CAM_PIN_RESET  -1
#define CAM_PIN_XCLK   10
#define CAM_PIN_SIOD   40
#define CAM_PIN_SIOC   39
#define CAM_PIN_D7     48
#define CAM_PIN_D6     11
#define CAM_PIN_D5     12
#define CAM_PIN_D4     14
#define CAM_PIN_D3     16
#define CAM_PIN_D2     18
#define CAM_PIN_D1     17
#define CAM_PIN_D0     15
#define CAM_PIN_VSYNC  38
#define CAM_PIN_HREF   47
#define CAM_PIN_PCLK   13

// onboard PDM mic (clock + data, not standard I2S)
#define MIC_IS_PDM      1
#define MIC_I2S_PORT   I2S_NUM_0
#define MIC_PIN_CLK    42
#define MIC_PIN_DATA   41

#define SERVO_X_PIN     2   // XIAO D1
#define SERVO_Y_PIN     4   // XIAO D3
#define SERVO_PIN       SERVO_X_PIN
#define STATUS_LED_PIN 21
#define STATUS_LED_ACTIVE_LOW 1

#elif defined(BOARD_PROFILE_ESP32CAM)

#define CAM_PIN_PWDN   32
#define CAM_PIN_RESET  -1
#define CAM_PIN_XCLK    0
#define CAM_PIN_SIOD   26
#define CAM_PIN_SIOC   27
#define CAM_PIN_D7     35
#define CAM_PIN_D6     34
#define CAM_PIN_D5     39
#define CAM_PIN_D4     36
#define CAM_PIN_D3     21
#define CAM_PIN_D2     19
#define CAM_PIN_D1     18
#define CAM_PIN_D0      5
#define CAM_PIN_VSYNC  25
#define CAM_PIN_HREF   23
#define CAM_PIN_PCLK   22

// camera occupies I2S0 on classic ESP32
#define MIC_I2S_PORT   I2S_NUM_1
#define MIC_PIN_SCK    14
#define MIC_PIN_WS     15
#define MIC_PIN_SD      2

#define SERVO_X_PIN    13
#define SERVO_Y_PIN    14
#define SERVO_PIN      SERVO_X_PIN
#define STATUS_LED_PIN 33
#define STATUS_LED_ACTIVE_LOW 1

#else
#error "Define BOARD_PROFILE_NANO_ESP32 or BOARD_PROFILE_ESP32CAM"
#endif

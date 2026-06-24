#include "audio_task.h"
#include <Arduino.h>
#include <driver/i2s.h>
#include "boards.h"
#include "config.h"
#include "protocol.h"
#include "net_ws.h"

static volatile bool micOk = false;

#if defined(MIC_IS_PDM)

// PDM mic (XIAO Sense): driver delivers 16-bit samples directly
static void audioTask(void *) {
  static int16_t pcm[AUDIO_CHUNK_SAMPLES];
  for (;;) {
    size_t got = 0;
    if (i2s_read(MIC_I2S_PORT, pcm, sizeof(pcm), &got, portMAX_DELAY) != ESP_OK || got == 0)
      continue;
    if (netConnected()) netSendFrame(FRAME_AUDIO, (const uint8_t *)pcm, got, NET_AUDIO_SEND_WAIT_MS);
  }
}

#else

static void audioTask(void *) {
  static int32_t raw[AUDIO_CHUNK_SAMPLES];
  static int16_t pcm[AUDIO_CHUNK_SAMPLES];
  for (;;) {
    size_t got = 0;
    if (i2s_read(MIC_I2S_PORT, raw, sizeof(raw), &got, portMAX_DELAY) != ESP_OK || got == 0)
      continue;
    size_t n = got / sizeof(int32_t);
    for (size_t i = 0; i < n; i++) {
      int32_t v = raw[i] >> AUDIO_GAIN_SHIFT;
      if (v > INT16_MAX) v = INT16_MAX;
      else if (v < INT16_MIN) v = INT16_MIN;
      pcm[i] = (int16_t)v;
    }
    if (netConnected()) netSendFrame(FRAME_AUDIO, (const uint8_t *)pcm, n * sizeof(int16_t), NET_AUDIO_SEND_WAIT_MS);
  }
}

#endif

void audioTaskStart() {
  i2s_config_t cfg = {
#if defined(MIC_IS_PDM)
      .mode = (i2s_mode_t)(I2S_MODE_MASTER | I2S_MODE_RX | I2S_MODE_PDM),
#else
      .mode = (i2s_mode_t)(I2S_MODE_MASTER | I2S_MODE_RX),
#endif
      .sample_rate = AUDIO_SAMPLE_RATE,
#if defined(MIC_IS_PDM)
      .bits_per_sample = I2S_BITS_PER_SAMPLE_16BIT,
#else
      .bits_per_sample = I2S_BITS_PER_SAMPLE_32BIT,
#endif
      .channel_format = I2S_CHANNEL_FMT_ONLY_LEFT,
      .communication_format = I2S_COMM_FORMAT_STAND_I2S,
      .intr_alloc_flags = ESP_INTR_FLAG_LEVEL1,
      .dma_buf_count = 8,
      .dma_buf_len = AUDIO_CHUNK_SAMPLES,
      .use_apll = false,
      .tx_desc_auto_clear = false,
      .fixed_mclk = 0,
  };
  if (i2s_driver_install(MIC_I2S_PORT, &cfg, 0, nullptr) != ESP_OK) {
    log_e("i2s install failed - no mic stream");
    return;
  }
#if defined(MIC_IS_PDM)
  i2s_pin_config_t pins = {
      .mck_io_num = I2S_PIN_NO_CHANGE,
      .bck_io_num = I2S_PIN_NO_CHANGE,
      .ws_io_num = MIC_PIN_CLK,   // PDM clock rides the WS line
      .data_out_num = I2S_PIN_NO_CHANGE,
      .data_in_num = MIC_PIN_DATA,
  };
#else
  i2s_pin_config_t pins = {
      .mck_io_num = I2S_PIN_NO_CHANGE,
      .bck_io_num = MIC_PIN_SCK,
      .ws_io_num = MIC_PIN_WS,
      .data_out_num = I2S_PIN_NO_CHANGE,
      .data_in_num = MIC_PIN_SD,
  };
#endif
  if (i2s_set_pin(MIC_I2S_PORT, &pins) != ESP_OK) {
    log_e("i2s set_pin failed - no mic stream");
    i2s_driver_uninstall(MIC_I2S_PORT);
    return;
  }
  micOk = true;
  xTaskCreatePinnedToCore(audioTask, "mic", 4096, nullptr, 6, nullptr, 0);
}

bool audioOk() { return micOk; }

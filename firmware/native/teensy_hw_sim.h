// SPDX-License-Identifier: Apache-2.0
//
// Pin-level native Teensy 4.1 hardware bridge compiling TeensyIO + BoardController
// + LineReader against physical Teensy GPIO pin callbacks (including bit-by-bit
// CPOL=0/CPHA=0 MSBFIRST SPI pin edges on pins 13/11/12).

#pragma once

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef struct ws_thw_sim ws_thw_sim;

typedef struct {
  void *ctx;
  void (*on_pin_change)(void *ctx, int teensy_pin, int mode, int out_level, uint32_t pwm_hz);
  int (*on_pin_read)(void *ctx, int teensy_pin);
  int (*on_adc_read_raw)(void *ctx, int teensy_pin);
  int (*on_i2c_write)(void *ctx, uint8_t address, const uint8_t *data, size_t len, int send_stop);
  int (*on_i2c_read)(void *ctx, uint8_t address, uint8_t *data, size_t len);
  uint32_t (*on_freq_count)(void *ctx, int teensy_pin, uint32_t gate_us);
  void (*on_delay_us)(void *ctx, uint32_t us);
} ws_thw_callbacks;

ws_thw_sim *ws_thw_new(const ws_thw_callbacks *callbacks, int link_up);
void ws_thw_free(ws_thw_sim *sim);

void ws_thw_link(ws_thw_sim *sim, int up);
const char *ws_thw_feed(ws_thw_sim *sim, const char *line);
const char *ws_thw_putc(ws_thw_sim *sim, int ch);

int ws_thw_pin_mode(const ws_thw_sim *sim, int teensy_pin);
int ws_thw_pin_out(const ws_thw_sim *sim, int teensy_pin);
uint32_t ws_thw_pin_pwm_hz(const ws_thw_sim *sim, int teensy_pin);
uint8_t ws_thw_last_spi_mode(const ws_thw_sim *sim);
uint8_t ws_thw_last_spi_bit_order(const ws_thw_sim *sim);

#ifdef __cplusplus
}
#endif

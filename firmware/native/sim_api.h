// SPDX-License-Identifier: Apache-2.0

#pragma once

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef struct ws_sim ws_sim;

typedef struct ws_callbacks {
  void *ctx;
  void (*write)(void *ctx, int sig, int level);
  int (*read)(void *ctx, int sig);
  void (*clock)(void *ctx, int on, uint32_t hz);
  void (*shift)(void *ctx, const uint8_t *mosi, uint8_t *miso, size_t n, uint32_t sclk_hz, uint32_t cs_us);
  int (*adc)(void *ctx, int sig);
  int (*i2c_read)(void *ctx, int address, int reg, uint8_t *data, size_t n);
  int (*i2c_write)(void *ctx, int address, int reg, const uint8_t *data, size_t n);
  uint32_t (*count_edges)(void *ctx, int sig, uint32_t gate_ms);
  void (*delay_ms)(void *ctx, uint32_t ms);
  void (*delay_us)(void *ctx, uint32_t us);
} ws_callbacks;

ws_sim *ws_sim_new(const ws_callbacks *callbacks, int link_up);
void ws_sim_free(ws_sim *sim);
void ws_sim_link(ws_sim *sim, int up);
void ws_sim_poll(ws_sim *sim);
const char *ws_sim_feed(ws_sim *sim, const char *line);
const char *ws_sim_putc(ws_sim *sim, int ch);

int ws_sig_count(void);
const char *ws_sig_name(int sig);
int ws_sig_kind(int sig);
int ws_sig_pin(int sig);
int ws_sig_mezz_pin(int sig);
uint16_t ws_protocol_version(void);

#ifdef __cplusplus
}
#endif

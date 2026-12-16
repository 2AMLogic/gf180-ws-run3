// SPDX-License-Identifier: Apache-2.0
// Plain C ABI wrapper around cal_cob::Core for Python ctypes host simulation.

#pragma once

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef struct CalCobHandle CalCobHandle;

// Select index values: 0 = SEL, 1 = AUX, 2 = AF, 3 = EF, 4 = RF
CalCobHandle* cal_cob_create(void);
void cal_cob_destroy(CalCobHandle* handle);

void cal_cob_reset(CalCobHandle* handle);
void cal_cob_set_clock_hz(CalCobHandle* handle, uint32_t clk_hz);
uint32_t cal_cob_clock_hz(const CalCobHandle* handle);
void cal_cob_advance_us(CalCobHandle* handle, uint32_t dt_us);

void cal_cob_spi_transfer(
    CalCobHandle* handle,
    uint8_t select_idx,
    const uint8_t* mosi,
    uint8_t* miso,
    size_t len
);

uint8_t cal_cob_ready(const CalCobHandle* handle);
// Level of PB8 / LED_ACT: 0 = D1 lit, 1 = dark.
uint8_t cal_cob_led_act_level(const CalCobHandle* handle);
uint16_t cal_cob_active_relay_mask(const CalCobHandle* handle);
uint16_t cal_cob_target_relay_mask(const CalCobHandle* handle);
uint32_t cal_cob_ro_out_hz(const CalCobHandle* handle);
uint16_t cal_cob_sel_outputs(const CalCobHandle* handle);
uint32_t cal_cob_bbm_count(const CalCobHandle* handle);
uint8_t cal_cob_peek_aux(const CalCobHandle* handle, uint8_t addr);

#ifdef __cplusplus
}
#endif

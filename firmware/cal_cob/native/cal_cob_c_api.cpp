// SPDX-License-Identifier: Apache-2.0
#include "cal_cob_c_api.h"
#include "cal_cob_core.h"

struct CalCobHandle {
    cal_cob::Core core;
};

extern "C" {

CalCobHandle* cal_cob_create(void) {
    return new CalCobHandle{};
}

void cal_cob_destroy(CalCobHandle* handle) {
    delete handle;
}

void cal_cob_reset(CalCobHandle* handle) {
    if (handle != nullptr) {
        handle->core.reset();
    }
}

void cal_cob_set_clock_hz(CalCobHandle* handle, uint32_t clk_hz) {
    if (handle != nullptr) {
        handle->core.set_clock_hz(clk_hz);
    }
}

uint32_t cal_cob_clock_hz(const CalCobHandle* handle) {
    return handle != nullptr ? handle->core.clock_hz() : 0u;
}

void cal_cob_advance_us(CalCobHandle* handle, uint32_t dt_us) {
    if (handle != nullptr) {
        handle->core.advance_us(dt_us);
    }
}

void cal_cob_spi_transfer(
    CalCobHandle* handle,
    uint8_t select_idx,
    const uint8_t* mosi,
    uint8_t* miso,
    size_t len
) {
    if (handle == nullptr || select_idx > 4u) {
        return;
    }
    handle->core.spi_transfer(
        static_cast<cal_cob::Select>(select_idx),
        mosi,
        miso,
        len
    );
}

uint8_t cal_cob_led_act_level(const CalCobHandle* handle) {
    return (handle == nullptr || handle->core.led_act_pin_level()) ? 1u : 0u;
}

uint8_t cal_cob_ready(const CalCobHandle* handle) {
    return (handle != nullptr && handle->core.ready()) ? 1u : 0u;
}

uint16_t cal_cob_active_relay_mask(const CalCobHandle* handle) {
    return handle != nullptr ? handle->core.active_relay_mask() : 0u;
}

uint16_t cal_cob_target_relay_mask(const CalCobHandle* handle) {
    return handle != nullptr ? handle->core.target_relay_mask() : 0u;
}

uint32_t cal_cob_ro_out_hz(const CalCobHandle* handle) {
    return handle != nullptr ? handle->core.ro_out_hz() : 0u;
}

uint16_t cal_cob_sel_outputs(const CalCobHandle* handle) {
    return handle != nullptr ? handle->core.sel_outputs() : 0u;
}

uint32_t cal_cob_bbm_count(const CalCobHandle* handle) {
    return handle != nullptr ? handle->core.break_before_make_count() : 0u;
}

uint8_t cal_cob_peek_aux(const CalCobHandle* handle, uint8_t addr) {
    return handle != nullptr ? handle->core.peek_aux(addr) : 0u;
}

}  // extern "C"

// SPDX-License-Identifier: Apache-2.0
#pragma once

#include "cal_cob_core.h"

namespace cal_cob {

// The target bus reports -1 when all CS lines are high and -2 on a collision.
// Writes reach the core only on release of a complete, unambiguous frame.
template <typename Hardware>
class Target {
public:
    explicit Target(Hardware& hardware) : hw_(hardware) {
        core_.set_clock_hz(25000000u);
    }

    void poll() {
        core_.advance_us(hw_.elapsed_us());
        const int selected = hw_.selected();
        if (!hw_.reset_released()) {
            if (!reset_held_) {
                hw_.end_frame();
                core_.reset();
                reset_held_ = true;
            }
            selected_ = -2;
        } else {
            reset_held_ = false;
            if (selected_ >= 0) {
                receive_byte(selected);
                if (selected != selected_) {
                    hw_.end_frame();
                    if (selected == -1 && length_ == sizeof(frame_)) {
                        core_.spi_transfer(static_cast<Select>(selected_), frame_, nullptr, length_);
                    }
                    selected_ = selected == -1 ? -1 : -2;
                }
            } else if (selected == -1) {
                selected_ = -1;
            } else if (selected_ == -1 && selected >= 0) {
                selected_ = selected;
                length_ = 0;
                reply_pending_ = false;
                hw_.begin_frame();
            } else {
                selected_ = -2;
            }
        }
        hw_.set_ro_divisor(core_.ro_divisor());
        hw_.apply_outputs(core_.active_relay_mask(), core_.ready() && !reset_held_,
                          core_.led_act_pin_level());
    }

private:
    void receive_byte(int selected) {
        if (hw_.byte_ready()) {
            const uint8_t byte = hw_.read_byte();
            if (length_ < sizeof(frame_)) {
                frame_[length_] = byte;
            }
            if (length_ <= sizeof(frame_)) {
                ++length_;
            }
            reply_pending_ = length_ == 1;
        }
        // RXNE can arrive before the last falling edge of the command byte.
        if (reply_pending_ && selected == selected_ && hw_.clock_idle()) {
            hw_.load_reply(core_.spi_reply(static_cast<Select>(selected_), frame_[0]));
            reply_pending_ = false;
        }
    }

    Hardware& hw_;
    Core core_;
    int selected_ = -2;
    uint8_t frame_[2]{};
    unsigned length_ = 0;
    bool reply_pending_ = false;
    bool reset_held_ = false;
};

}  // namespace cal_cob

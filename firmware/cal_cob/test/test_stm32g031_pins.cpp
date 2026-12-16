// SPDX-License-Identifier: Apache-2.0
// Exercise the flashable target with register storage in place of physical MMIO.
#include "hardware.h"
#include "target.h"

#include <cassert>
#include <map>

namespace {
constexpr uintptr_t gpio_a = 0x50000000;
constexpr uintptr_t gpio_b = 0x50000400;
constexpr uintptr_t gpio_c = 0x50000800;
constexpr uintptr_t rcc = 0x40021000;
constexpr uintptr_t spi1 = 0x40013000;
constexpr uintptr_t tim1 = 0x40012c00;
constexpr uintptr_t tim2 = 0x40000000;
constexpr uintptr_t systick = 0xe000e010;
std::map<uintptr_t, uint32_t> words;
uint8_t spi_byte;

void reset_registers() {
    words.clear();
    words[gpio_a] = 0xebffffff;  // GPIOx_MODER at reset (SWD on PA13/PA14).
    words[gpio_b] = words[gpio_c] = 0xffffffff;
    words[gpio_a + 0x10] = 0xb0;  // SEL, AUX and AF released
    words[gpio_b + 0x10] = 3;     // EF and RST_N released
    words[tim1 + 0x2c] = 0xffff;
    words[tim2 + 0x2c] = 0xffffffff;
}

unsigned pin_mode(uintptr_t port, unsigned pin) {
    return (words[port] >> (2 * pin)) & 3;
}

bool output_high(uintptr_t port, unsigned pin) {
    assert(pin_mode(port, pin) == 1);
    return (words[port + 0x14] & (1u << pin)) != 0;
}

void poll(cal_cob::Target<stm32g031::Hardware>& target) {
    target.poll();
    // Apply the last GPIO set/reset write on each port to its output latch.
    for (auto port : {gpio_a, gpio_b, gpio_c}) {
        auto& bsrr = words[port + 0x18];
        auto& odr = words[port + 0x14];
        odr = (odr & ~(bsrr >> 16)) | (bsrr & 0xffff);
        bsrr = 0;
    }
}

void frame(cal_cob::Target<stm32g031::Hardware>& target, unsigned cs_pin,
           uint8_t command, uint8_t data) {
    words[gpio_a + 0x10] &= ~(1u << cs_pin);
    poll(target);
    for (uint8_t byte : {command, data}) {
        spi_byte = byte;
        words[spi1 + 0x08] = 1;  // RXNE
        poll(target);
        words[spi1 + 0x08] = 0;
    }
    words[gpio_a + 0x10] |= 1u << cs_pin;
    poll(target);
}

unsigned timer_clock_mhz() {
    assert((words[rcc + 0x08] & 0x38) == 0x10);      // SWS = PLLR
    assert((words[rcc + 0x08] & 0x7f00) == 0);       // AHB and APB undivided
    assert((words[0x40022000] & 7) >= 2);            // flash latency at 64 MHz
    const uint32_t pll = words[rcc + 0x0c];
    assert((pll & 3) == 2 && (pll & (1u << 28)));    // HSI16 to PLLR
    return 16 * ((pll >> 8) & 0x7f) / (1 + ((pll >> 4) & 7)) / (1 + (pll >> 29));
}

void test_kelvin_relay_pads() {
    reset_registers();
    stm32g031::Hardware hw;
    cal_cob::Target<stm32g031::Hardware> target(hw);
    poll(target);
    for (unsigned address : {511u, 452u, 510u}) {
        frame(target, 4, 0x80, address & 0xff);
        frame(target, 4, 0x81, 0x04 | (address >> 8));
        assert(!output_high(gpio_a, 3));  // READY low during break
        assert(!output_high(gpio_a, 11) && !output_high(gpio_a, 12));
        const unsigned ticks_per_us = timer_clock_mhz();
        words[systick + 0x08] -= 499 * ticks_per_us;
        poll(target);
        assert(!output_high(gpio_a, 11) && !output_high(gpio_a, 12));
        words[systick + 0x08] -= ticks_per_us;
        poll(target);
        assert(output_high(gpio_a, 3) == (address == 510));  // open needs no make time

        assert(output_high(gpio_c, 6) == (address != 510));
        assert(output_high(gpio_a, 11) == (address == 511));  // U1 pad 18
        assert(output_high(gpio_a, 12) == (address == 452));  // U1 pad 19
        assert((words[0x40010000] & (3u << 3)) == 0);       // default PA11/12 mapping

        words[systick + 0x08] -= 2000 * ticks_per_us;
        poll(target);
        assert(output_high(gpio_a, 3));  // READY after contact settling
    }
}

void check_pa8_pwm(unsigned divisor) {
    // Trace from PA0 through TIM2 capture/TRGO to TIM1 external-clock PWM on PA8.
    assert(pin_mode(gpio_a, 0) == 2 && (words[gpio_a + 0x20] & 0xf) == 2);
    assert(pin_mode(gpio_a, 8) == 2 && (words[gpio_a + 0x24] & 0xf) == 2);
    assert(timer_clock_mhz() >= 50);  // 25 MHz input <= fTIM / 2 (DS12992)
    assert((words[rcc + 0x3c] & 1) && (words[rcc + 0x40] & (1u << 11)));
    assert((words[tim2 + 0x18] & 0xff) == 1);  // unfiltered TI1, each edge
    assert((words[tim2 + 0x20] & 0xf) == 1);   // rising capture enabled
    assert((words[tim2 + 0x04] & 0x70) == 0x30 && (words[tim2] & 1));
    assert(words[tim1 + 0x08] == 0x17);                  // SMS=7, TS=ITR1
    assert((words[tim1] & 0x71) == 1);                  // up-counting
    assert((words[tim1 + 0x18] & 0x10073) == 0x70);     // PWM2, output
    assert((words[tim1 + 0x20] & 3) == 1 && (words[tim1 + 0x44] & (1u << 15)));
    assert(words[tim1 + 0x28] == 0);                     // no prescaler
    assert(words[tim1 + 0x2c] + 1 == divisor);           // CLK edges per period
    assert(words[tim1 + 0x34] == divisor / 2);           // low for first half
}

void test_clock_to_ro_out() {
    reset_registers();
    stm32g031::Hardware hw;
    cal_cob::Target<stm32g031::Hardware> target(hw);
    poll(target);
    assert(pin_mode(gpio_a, 8) == 1 && !output_high(gpio_a, 8));
    frame(target, 4, 0x81, 0x08);  // SEL.RO_EN, default divide by 4
    check_pa8_pwm(4);
    frame(target, 5, 0xb0, 0x31);  // AUX.RO_CTRL, divide by 8
    check_pa8_pwm(8);
    words[tim1 + 0x14] = 0;
    frame(target, 4, 0x81, 0);     // AUX enable still holds the same divider
    check_pa8_pwm(8);
    assert(words[tim1 + 0x14] == 0); // no phase restart on an unchanged divisor
    for (unsigned shift = 1; shift <= 7; ++shift) {
        frame(target, 5, 0xb0, (shift << 4) | 1);
        check_pa8_pwm(1u << shift);
    }
    frame(target, 5, 0xb0, 0);
    assert(!output_high(gpio_a, 8) && !(words[tim1] & 1));
    frame(target, 5, 0xb0, 1);
    check_pa8_pwm(4);
    words[gpio_b + 0x10] &= ~2u;   // external RST_N
    poll(target);
    assert(!output_high(gpio_a, 8) && !(words[tim1] & 1));
}
}  // namespace

namespace stm32g031 {
volatile uint32_t& reg(uintptr_t base, unsigned offset) {
    uint32_t& word = words[base + offset];
    if (base == rcc && offset == 0 && (word & (1u << 24))) {
        word |= 1u << 25;  // PLLRDY
    }
    if (base == rcc && offset == 8) {
        word = (word & ~0x38u) | ((word & 7) << 3);  // SWS mirrors SW
    }
    return word;
}
volatile uint8_t& spi_data() { return spi_byte; }
}  // namespace stm32g031

int main() {
    test_kelvin_relay_pads();
    test_clock_to_ro_out();
}

// SPDX-License-Identifier: Apache-2.0
// Bare-metal STM32G031G8U6 (UFQFN-28, 3.3 V DVDD, 64 MHz from HSI16 via PLL)
// peripherals for board/cal_cob.kicad_pcb ("Surrogate Silicon Metrology Mezzanine").
//
// Pin assignment (matching scripts/cal_cob_pcb.py U1 netlist 1-to-1):
//   Pin  3: VDD      <- DVDD (3.3 V)
//   Pin  4: VSS      <- GND
//   Pin  5: PF2/NRST <- SWD_NRST (J2 0.1" Pin 5 + R19 10k / C7 100n)
//   Pin  6: PA0      <- CLK (25 MHz / programmable board clock -> TIM2_CH1)
//   Pin  7: PA1      <- SPI_SCLK (SPI1_SCK)
//   Pin  8: PA2      <- SPI_MOSI (SPI1_MOSI)
//   Pin  9: PA3      -> READY (open-drain / push-pull high when settled)
//   Pin 10: PA4      <- CS_N_SEL
//   Pin 11: PA5      <- CS_N_AUX
//   Pin 12: PA6      -> SPI_MISO (tri-stated Hi-Z whenever all 4 CS_N lines are high!)
//   Pin 13: PA7      <- CS_N_AF
//   Pin 14: PB0      <- CS_N_EF
//   Pin 15: PB1      <- RST_N (active-low die reset from controller)
//   Pin 16: PA8      -> RO_OUT (TIM1_CH1, gated CLK / 2^N)
//   Pin 17: PC6      -> GPIO_DRV1 (U3 2B -> K1, K2 CRF03-1A)
//   Pin 18: PA11     -> GPIO_DRV2 (U3 3B -> K3, K4 CRF03-1A)
//   Pin 19: PA12     -> GPIO_DRV3 (U3 4B -> K5, K6 CRF03-1A)
//   Pin 20: PA13     <> SWDIO (J2 0.1" Pin 4)
//   Pin 21: PA14     <- SWCLK (J2 0.1" Pin 2)
//   Pin 22: PA15     -> GPIO_DRV4 (U3 5B -> K7..K10 CRF03-1A)
//   Pin 23: PB3      -> GPIO_DRV5 (U3 1B -> K11 CRF03-1A)
//   Pin 24: PB4      -> GPIO_DRV6 (U2 4B -> K12 CRF03-1A)
//   Pin 25: PB5      -> GPIO_DRV7 (U2 3B -> K13 CRF03-1A)
//   Pin 26: PB6      -> GPIO_DRV8 (U2 2B -> K14 CRF03-1A)
//   Pin 27: PB7      -> GPIO_DRV9 (U2 1B -> K15..K18 CRF03-1A)
//   Pin 28: PB8      -> LED_ACT (D1 GREEN_SPI cathode: LOW lights it for 20 ms after each SPI frame;
//                       HIGH is dark and is held whenever MEAS_EN is set, i.e. during <20 fA sweeps)

#pragma once

#include "cal_cob_core.h"

#include <cstdint>
#include <initializer_list>

namespace stm32g031 {

// DS12992 pin functions and RM0444 peripheral addresses.
constexpr uintptr_t kGpioA = 0x50000000u;
constexpr uintptr_t kGpioB = 0x50000400u;
constexpr uintptr_t kGpioC = 0x50000800u;
constexpr uintptr_t kRcc = 0x40021000u;
constexpr uintptr_t kFlash = 0x40022000u;
constexpr uintptr_t kTim1 = 0x40012C00u;
constexpr uintptr_t kTim2 = 0x40000000u;
constexpr uintptr_t kSpi1 = 0x40013000u;
constexpr uintptr_t kSysTick = 0xE000E010u;
constexpr uint32_t kCounterMask = 0x00FFFFFFu;
constexpr uint32_t kSpi1Clock = 1u << 12;
constexpr uint32_t kSpiEnable = 1u << 6;
constexpr uint32_t kSoftwareNss = 1u << 9;  // SSI=0 selects the SPI slave.
constexpr uint32_t kRxNotEmpty = 1u;
constexpr uint32_t kCyclesPerUs = 64;
constexpr unsigned kRoOut = 8;
constexpr unsigned kMiso = 6;
constexpr unsigned kActivityLed = 8;

volatile uint32_t& reg(uintptr_t base, unsigned offset);
volatile uint8_t& spi_data();

inline void mode(uintptr_t gpio, unsigned pin, uint32_t value) {
    auto& moder = reg(gpio, 0x00);
    moder = (moder & ~(3u << (pin * 2))) | (value << (pin * 2));
}

inline void write_pins(uintptr_t gpio, uint32_t mask, uint32_t high) {
    reg(gpio, 0x18) = (high & mask) | ((mask & ~high) << 16);
}

class Hardware {
public:
    Hardware() {
        configure_system_clock();
        reg(kRcc, 0x34) |= 0x7u;  // GPIOA/B/C clocks
        reg(kRcc, 0x3C) |= 1u;  // TIM2 on APB1
        reg(kRcc, 0x40) |= kSpi1Clock | (1u << 11);  // SPI1 and TIM1 on APB2
        const uint32_t clock_enable = reg(kRcc, 0x40);
        (void)clock_enable;

        write_pins(kGpioB, 1u << kActivityLed, 1u << kActivityLed);
        mode(kGpioB, kActivityLed, 1u);  // Set the output latch high before enabling PB8.
        apply_outputs(0, false, true);
        for (unsigned pin : {3u, 11u, 12u, 15u}) {
            mode(kGpioA, pin, 1u);
        }
        for (unsigned pin : {3u, 4u, 5u, 6u, 7u}) {
            mode(kGpioB, pin, 1u);
        }
        mode(kGpioC, 6, 1u);
        for (unsigned pin : {4u, 5u, 7u}) {
            mode(kGpioA, pin, 0u);
            pull_up(kGpioA, pin);
        }
        mode(kGpioB, 0, 0u);
        pull_up(kGpioB, 0);
        mode(kGpioB, 1, 0u);  // RST_N
        mode(kGpioA, 1, 2u);  // SPI1 SCK, AF0
        mode(kGpioA, 2, 2u);  // SPI1 MOSI, AF0
        end_frame();          // SPI1 MISO PA6 stays high-Z until a valid chip select.
        reg(kGpioA, 0x08) |= 2u << (kMiso * 2);  // Fast enough for 1 MHz SCK.

        configure_ro_timers();
        reg(kSysTick, 0x04) = kCounterMask;
        reg(kSysTick, 0x08) = 0u;
        reg(kSysTick, 0x00) = 5u;  // Core clock, enable, no interrupt.
        previous_tick_ = reg(kSysTick, 0x08);
    }

    uint32_t elapsed_us() {
        const uint32_t tick = reg(kSysTick, 0x08);
        const uint32_t cycles = (previous_tick_ - tick) & kCounterMask;
        const uint32_t us = cycles / kCyclesPerUs;
        previous_tick_ = (previous_tick_ - us * kCyclesPerUs) & kCounterMask;
        return us;
    }

    int selected() const {
        const uint32_t a = reg(kGpioA, 0x10);
        const uint32_t b = reg(kGpioB, 0x10);
        const uint32_t selects = ((a >> 4) & 3u) | ((a >> 5) & 4u) | ((b & 1u) << 3);
        switch (selects) {
            case 0xEu: return static_cast<int>(cal_cob::Select::kSel);
            case 0xDu: return static_cast<int>(cal_cob::Select::kAux);
            case 0xBu: return static_cast<int>(cal_cob::Select::kAf);
            case 0x7u: return static_cast<int>(cal_cob::Select::kEf);
            case 0xFu: return -1;
            default: return -2;
        }
    }

    bool reset_released() const { return (reg(kGpioB, 0x10) & (1u << 1)) != 0; }
    bool byte_ready() const { return (reg(kSpi1, 0x08) & kRxNotEmpty) != 0; }
    bool clock_idle() const { return (reg(kGpioA, 0x10) & (1u << 1)) == 0; }
    uint8_t read_byte() const { return spi_data(); }

    void begin_frame() {
        load_reply(0);
        mode(kGpioA, kMiso, 2u);
    }

    void load_reply(uint8_t byte) {
        // Re-arm at the byte boundary with the data already loaded. The master
        // leaves a gap with SCK low and CS asserted after the address byte.
        reg(kRcc, 0x30) |= kSpi1Clock;
        reg(kRcc, 0x30) &= ~kSpi1Clock;
        reg(kSpi1, 0x00) = kSoftwareNss;  // Mode 0, MSB first, full-duplex slave.
        reg(kSpi1, 0x04) = (7u << 8) | (1u << 12);  // 8-bit words and RX FIFO threshold.
        spi_data() = byte;
        reg(kSpi1, 0x00) = kSoftwareNss | kSpiEnable;
    }

    void end_frame() {
        mode(kGpioA, kMiso, 0u);
        reg(kSpi1, 0x00) = 0u;
    }

    void set_ro_divisor(uint8_t divisor) {
        if (divisor == ro_divisor_) {
            return;
        }
        ro_divisor_ = divisor;
        // Disconnect PWM with the GPIO latch low before changing period or stopping.
        mode(kGpioA, kRoOut, 1u);
        reg(kTim2, 0x00) = 0u;
        reg(kTim1, 0x00) = 0u;
        if (divisor == 0) {
            return;
        }

        reg(kTim1, 0x2C) = divisor - 1u;  // ARR, input edges per period
        reg(kTim1, 0x34) = divisor / 2u;  // CCR1, input edges before rising
        reg(kTim1, 0x14) = 1u;            // UG reloads the counter at zero (PWM2 low).
        mode(kGpioA, kRoOut, 2u);
        reg(kTim1, 0x00) = 1u;
        reg(kTim2, 0x00) = 1u;
    }

    void apply_outputs(uint16_t relays, bool ready, bool led_high) {
        const uint32_t outputs = relays | (static_cast<uint32_t>(ready) << 16) |
                                 (static_cast<uint32_t>(led_high) << 17);
        if (outputs == applied_outputs_) {
            return;
        }
        applied_outputs_ = outputs;
        write_pins(kGpioA, (1u << 3) | (1u << 11) | (1u << 12) | (1u << 15),
                   (static_cast<uint32_t>(ready) << 3) | ((relays & 0x06u) << 10) |
                   ((relays & 0x08u) << 12));
        write_pins(kGpioB, 0x01F8u, ((relays & 0x01F0u) >> 1) |
                   (static_cast<uint32_t>(led_high) << kActivityLed));
        write_pins(kGpioC, 1u << 6, (relays & 1u) << 6);
    }

private:
    static void configure_system_clock() {
        // A 25 MHz TI1 input needs at least a 50 MHz timer clock (DS12992).
        // Both timers run at HCLK with the reset AHB/APB prescalers.
        auto& acr = reg(kFlash, 0x00);
        acr = (acr & ~7u) | 2u;  // Range 1, two flash wait states before raising HCLK.
        while ((acr & 7u) != 2u) {}
        reg(kRcc, 0x0C) = 2u | (8u << 8) | (1u << 29) | (1u << 28);  // HSI16 * 8 / 2
        reg(kRcc, 0x00) |= 1u << 24;
        while (!(reg(kRcc, 0x00) & (1u << 25))) {}  // PLLRDY
        reg(kRcc, 0x08) = (reg(kRcc, 0x08) & ~7u) | 2u;
        while ((reg(kRcc, 0x08) & (7u << 3)) != (2u << 3)) {}  // SWS = PLLR
    }

    static void configure_ro_timers() {
        // PA0 AF2 -> TIM2_CH1. A capture emits a TRGO pulse for every CLK
        // rising edge, including when CC1IF is already set (RM0444, TIM2_CR2).
        reg(kGpioA, 0x20) = (reg(kGpioA, 0x20) & ~0xFu) | 2u;
        mode(kGpioA, 0, 2u);
        reg(kTim2, 0x18) = 1u;       // CC1S=TI1, no filter or prescaler
        reg(kTim2, 0x04) = 3u << 4;  // MMS=compare pulse
        reg(kTim2, 0x20) = 1u;       // CC1E, rising edge

        // RM0444 table 119: TIM1 ITR1 is TIM2_TRGO. Each pulse advances
        // TIM1 by one tick, even if the external clock changes or pauses.
        reg(kTim1, 0x08) = (1u << 4) | 7u;  // TS=ITR1, external clock mode 1
        reg(kTim1, 0x18) = 7u << 4;         // CH1 PWM mode 2
        reg(kTim1, 0x20) = 1u;              // CC1E
        reg(kTim1, 0x44) = 1u << 15;        // main output enable (MOE)

        write_pins(kGpioA, 1u << kRoOut, 0);
        mode(kGpioA, kRoOut, 1u);  // drive low until enabled
        reg(kGpioA, 0x24) = (reg(kGpioA, 0x24) & ~0xFu) | 2u;  // PA8 AF2 = TIM1_CH1
        reg(kGpioA, 0x08) |= 3u << (kRoOut * 2);                // very high speed at up to CLK/2
    }

    void pull_up(uintptr_t gpio, unsigned pin) {
        auto& pupdr = reg(gpio, 0x0C);
        pupdr = (pupdr & ~(3u << (pin * 2))) | (1u << (pin * 2));
    }

    uint32_t previous_tick_ = 0;
    uint8_t ro_divisor_ = 0;
    uint32_t applied_outputs_ = UINT32_MAX;
};

}  // namespace stm32g031

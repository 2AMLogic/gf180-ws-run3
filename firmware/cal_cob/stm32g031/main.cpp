// SPDX-License-Identifier: Apache-2.0
// Bare-metal STM32G031G8U6 (UFQFN-28, 3.3 V DVDD, reset-default 16 MHz HSI)
// target entrypoint for board/cal_cob.kicad_pcb ("Surrogate Silicon Metrology Mezzanine").
//
// Pin assignment (matching scripts/cal_cob_pcb.py U1 netlist 1-to-1):
//   Pin  3: VDD      <- DVDD (3.3 V)
//   Pin  4: VSS      <- GND
//   Pin  5: PF2/NRST <- SWD_NRST (J2 0.1" Pin 5 + R19 10k / C7 100n)
//   Pin  6: PA0      <- CLK (25 MHz / programmable board clock -> TIM2_ETR)
//   Pin  7: PA1      <- SPI_SCLK (SPI1_SCK)
//   Pin  8: PA2      <- SPI_MOSI (SPI1_MOSI)
//   Pin  9: PA3      -> READY (open-drain / push-pull high when settled)
//   Pin 10: PA4      <- CS_N_SEL
//   Pin 11: PA5      <- CS_N_AUX
//   Pin 12: PA6      -> SPI_MISO (tri-stated Hi-Z whenever all 4 CS_N lines are high!)
//   Pin 13: PA7      <- CS_N_AF
//   Pin 14: PB0      <- CS_N_EF
//   Pin 15: PB1      <- RST_N (active-low die reset from controller)
//   Pin 16: PA8      -> RO_OUT (CLK / 2^N timer/MCO output, gated by RO_EN)
//   Pin 17: PC6      -> GPIO_DRV1 (U3 2B -> K1, K2 CRF03-1A)
//   Pin 18: PA9      -> GPIO_DRV2 (U3 3B -> K3, K4 CRF03-1A)
//   Pin 19: PA10     -> GPIO_DRV3 (U3 4B -> K5, K6 CRF03-1A)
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

#include "target.h"

#include <cstdint>

namespace {

// DS12992 AF0 and RM0444 peripheral addresses.
constexpr uintptr_t kGpioA = 0x50000000u;
constexpr uintptr_t kGpioB = 0x50000400u;
constexpr uintptr_t kGpioC = 0x50000800u;
constexpr uintptr_t kRcc = 0x40021000u;
constexpr uintptr_t kSpi1 = 0x40013000u;
constexpr uintptr_t kSysTick = 0xE000E010u;
constexpr uint32_t kCounterMask = 0x00FFFFFFu;
constexpr uint32_t kSpi1Clock = 1u << 12;
constexpr uint32_t kSpiEnable = 1u << 6;
constexpr uint32_t kSoftwareNss = 1u << 9;  // SSI=0 selects the SPI slave.
constexpr uint32_t kRxNotEmpty = 1u;
constexpr unsigned kMiso = 6;
constexpr unsigned kActivityLed = 8;

volatile uint32_t& reg(uintptr_t base, unsigned offset) {
    return *reinterpret_cast<volatile uint32_t*>(base + offset);
}

volatile uint8_t& spi_data() {
    return *reinterpret_cast<volatile uint8_t*>(kSpi1 + 0x0Cu);
}

void mode(uintptr_t gpio, unsigned pin, uint32_t value) {
    auto& moder = reg(gpio, 0x00);
    moder = (moder & ~(3u << (pin * 2))) | (value << (pin * 2));
}

void write_pins(uintptr_t gpio, uint32_t mask, uint32_t high) {
    reg(gpio, 0x18) = (high & mask) | ((mask & ~high) << 16);
}

class Hardware {
public:
    Hardware() {
        reg(kRcc, 0x34) |= 0x7u;  // GPIOA/B/C clocks
        reg(kRcc, 0x40) |= kSpi1Clock;
        const uint32_t clock_enable = reg(kRcc, 0x40);
        (void)clock_enable;

        write_pins(kGpioB, 1u << kActivityLed, 1u << kActivityLed);
        mode(kGpioB, kActivityLed, 1u);  // Set the output latch high before enabling PB8.
        apply_outputs(0, false, true);
        for (unsigned pin : {3u, 9u, 10u, 15u}) {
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

        reg(kSysTick, 0x04) = kCounterMask;
        reg(kSysTick, 0x08) = 0u;
        reg(kSysTick, 0x00) = 5u;  // Core clock, enable, no interrupt.
        previous_tick_ = reg(kSysTick, 0x08);
    }

    uint32_t elapsed_us() {
        const uint32_t tick = reg(kSysTick, 0x08);
        const uint32_t cycles = (previous_tick_ - tick) & kCounterMask;
        previous_tick_ = (previous_tick_ - (cycles & ~15u)) & kCounterMask;
        return cycles / 16u;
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

    void apply_outputs(uint16_t relays, bool ready, bool led_high) {
        const uint32_t outputs = relays | (static_cast<uint32_t>(ready) << 16) |
                                 (static_cast<uint32_t>(led_high) << 17);
        if (outputs == applied_outputs_) {
            return;
        }
        applied_outputs_ = outputs;
        write_pins(kGpioA, (1u << 3) | (1u << 9) | (1u << 10) | (1u << 15),
                   (static_cast<uint32_t>(ready) << 3) | ((relays & 0x06u) << 8) |
                   ((relays & 0x08u) << 12));
        write_pins(kGpioB, 0x01F8u, ((relays & 0x01F0u) >> 1) |
                   (static_cast<uint32_t>(led_high) << kActivityLed));
        write_pins(kGpioC, 1u << 6, (relays & 1u) << 6);
    }

private:
    void pull_up(uintptr_t gpio, unsigned pin) {
        auto& pupdr = reg(gpio, 0x0C);
        pupdr = (pupdr & ~(3u << (pin * 2))) | (1u << (pin * 2));
    }

    uint32_t previous_tick_ = 0;
    uint32_t applied_outputs_ = UINT32_MAX;
};

}  // namespace

#ifdef STM32G031xx
int main() {
    Hardware hw;
    cal_cob::Target<Hardware> target(hw);
    for (;;) {
        target.poll();
    }
}
#endif

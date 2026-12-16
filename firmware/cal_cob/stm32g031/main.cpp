// SPDX-License-Identifier: Apache-2.0
// Bare-metal STM32G031G8U6 (UFQFN-28, 3.3 V DVDD, internal 64 MHz HSI PLL)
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

#include "cal_cob_core.h"

#include <cstdint>

namespace {

struct GpioShadow {
    uint16_t relay_mask = 0;
    bool ready = false;
    bool miso_oe = false;
    bool led_act_level = true;  // PB8: false lights D1
    uint32_t ro_out_hz = 0;
};

void apply_hardware_outputs(const cal_cob::Core& core, bool any_cs_active, GpioShadow& hw) {
    hw.relay_mask = core.active_relay_mask();
    hw.ready = core.ready();
    // Strictly tri-state SPI_MISO (PA6 -> Hi-Z) whenever all 4 chip-selects are deasserted
    hw.miso_oe = any_cs_active;
    hw.ro_out_hz = core.ro_out_hz();
    hw.led_act_level = core.led_act_pin_level();
}

}  // namespace

#ifdef STM32G031xx
int main() {
    cal_cob::Core core;
    core.set_clock_hz(25000000u);
    GpioShadow hw{};
    for (;;) {
        // On target hardware, EXTI edges on CS_N_{SEL,AUX,AF,EF} frame 2-byte SPI1
        // transactions and SysTick advances break-before-make timers by 100 us ticks.
        core.advance_us(100u);
        apply_hardware_outputs(core, false, hw);
    }
}
#endif

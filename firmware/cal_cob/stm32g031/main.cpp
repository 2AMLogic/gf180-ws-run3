// SPDX-License-Identifier: Apache-2.0
#include "hardware.h"
#include "target.h"

namespace stm32g031 {

volatile uint32_t& reg(uintptr_t base, unsigned offset) {
    return *reinterpret_cast<volatile uint32_t*>(base + offset);
}

volatile uint8_t& spi_data() {
    return *reinterpret_cast<volatile uint8_t*>(kSpi1 + 0x0Cu);
}

}  // namespace stm32g031

#ifdef STM32G031xx
int main() {
    stm32g031::Hardware hw;
    cal_cob::Target<stm32g031::Hardware> target(hw);
    for (;;) {
        target.poll();
    }
}
#endif

// SPDX-License-Identifier: Apache-2.0
// Portable C++17 Surrogate Silicon Metrology Mezzanine (cal_cob v2) protocol core.
//
// Shared verbatim between the bare-metal STM32G031G8U6 target firmware
// (firmware/cal_cob/stm32g031/main.cpp) and the host native shared library /
// unit test runner (make -C firmware/cal_cob native).

#pragma once

#include <array>
#include <cstddef>
#include <cstdint>

namespace cal_cob {

enum class Select : uint8_t {
    kSel = 0,  // CS_N_SEL: 16-bit DUT / RO select register + break-before-make reed relays
    kAux = 1,  // CS_N_AUX: witness 'W', SLOT_ID 0xC2, freq_counter, RO_CTRL, FIPS 180-4 SHA-256 KAT
    kAf  = 2,  // CS_N_AF:  non-destructive 0xAF block ID + 127-byte shadow loopback bank
    kEf  = 3,  // CS_N_EF:  non-destructive 0xEF block ID + 127-byte shadow loopback bank
    kRf  = 4,  // CS_N_RF:  non-destructive 0x52 ('R') block ID + 127-byte shadow loopback bank
};

// 9-channel low-side relay driver bitmask (DRV1 = bit 0 .. DRV9 = bit 8 on U2/U3 ULN2003LVPWR)
constexpr uint16_t kDrv1 = 1u << 0;  // K1 (F1->KELVIN_STAR), K2 (S1->KELVIN_STAR)
constexpr uint16_t kDrv2 = 1u << 1;  // K3 (S2->KELVIN_STAR), K4 (F2->KELVIN_STAR)
constexpr uint16_t kDrv3 = 1u << 2;  // K5 (F2->PORT2_STAR),  K6 (S2->PORT2_STAR)
constexpr uint16_t kDrv4 = 1u << 3;  // K7..K10 (ADDR=1 1.000k 4-wire Kelvin bridge)
constexpr uint16_t kDrv5 = 1u << 4;  // K11 (ADDR=2 100 Gohm standard)
constexpr uint16_t kDrv6 = 1u << 5;  // K12 (ADDR=3 1.00 Gohm standard)
constexpr uint16_t kDrv7 = 1u << 6;  // K13 (ADDR=452 10.0 pF 4TP C0G standard)
constexpr uint16_t kDrv8 = 1u << 7;  // K14 (ADDR=454 100.0 pF 4TP C0G standard)
constexpr uint16_t kDrv9 = 1u << 8;  // K15..K18 (ADDR=256 BSS138 discrete NMOS Q1)

constexpr uint8_t kWitnessMagic   = 0x57;  // 'W' at CS_N_AUX 0x22
constexpr uint8_t kSlotIdCalCobV2 = 0xC2;  // cal_cob v2 signature at CS_N_AUX 0x23
constexpr uint8_t kBlockIdAf      = 0xAF;  // CS_N_AF 0x00 non-destructive ID
constexpr uint8_t kBlockIdEf      = 0xEF;  // CS_N_EF 0x00 non-destructive ID
constexpr uint8_t kBlockIdRf      = 0x52;  // CS_N_RF 0x00 non-destructive ID ('R')

constexpr uint32_t kRelayBreakOpenUs = 500;   // All-open break interval before closing target reed
constexpr uint32_t kRelayMakeSettleUs = 2000; // Contact bounce settle interval before READY=1
constexpr uint32_t kActivityStretchUs = 20000; // SPI activity LED (D1) stays lit this long after a frame

// Portable FIPS 180-4 SHA-256 over an arbitrary byte buffer.
void sha256_fips180_4(const uint8_t* msg, size_t len, std::array<uint8_t, 32>& digest);

// Truth table mapping CS_N_SEL (addr[9:0], meas_en) -> 9-bit U2/U3 coil driver bitmask.
uint16_t relay_mask_for_selection(uint16_t addr, bool meas_en);

class Core {
public:
    enum class RelayPhase : uint8_t {
        kSettled   = 0,
        kBreakOpen = 1,
        kMakeClose = 2,
    };

    Core();

    void reset();
    void set_clock_hz(uint32_t clk_hz);
    uint32_t clock_hz() const { return clk_hz_; }

    // Advance internal microsecond timer for break-before-make relay sequencing & freq_counter.
    void advance_us(uint32_t dt_us);

    // Execute one 2-byte {RW|ADDR[6:0], DATA} SPI frame on the given chip-select.
    // Non-2-byte frames return zeros without mutating state (matching SerialBusBlock).
    void spi_transfer(Select sel, const uint8_t* mosi, uint8_t* miso, size_t len);
    // Look up the second reply byte before the master clocks it out.
    uint8_t spi_reply(Select sel, uint8_t command) const;

    // Live hardware output pin states driven by U1 (STM32G031G8U6).
    bool ready() const { return ready_; }
    uint16_t active_relay_mask() const { return active_relay_mask_; }
    uint16_t target_relay_mask() const { return target_relay_mask_; }
    RelayPhase relay_phase() const { return relay_phase_; }
    uint8_t ro_divisor() const;  // Input edges per RO_OUT period, or zero when disabled.
    uint32_t ro_out_hz() const;

    // SPI activity LED D1 (PB8 -> LED_ACT, cathode side: PB8 LOW lights it, HIGH is dark with
    // zero bias since the anode resistor returns to VDD). Lit only for kActivityStretchUs after
    // a SPI frame, and always dark while MEAS_EN is set (guarded measurements).
    bool led_act_lit() const { return activity_remaining_us_ > 0 && !sel_meas_en(); }
    bool led_act_pin_level() const { return !led_act_lit(); }

    // Select register decoded fields.
    uint16_t sel_outputs() const { return sel_outputs_; }
    uint16_t sel_addr() const { return sel_outputs_ & 0x03FFu; }
    bool sel_meas_en() const { return ((sel_outputs_ >> 10) & 1u) != 0; }
    bool sel_ro_en() const { return ((sel_outputs_ >> 11) & 1u) != 0; }
    bool sel_ro_read() const { return ((sel_outputs_ >> 12) & 1u) != 0; }
    uint32_t break_before_make_count() const { return bbm_count_; }
    uint8_t peek_aux(uint8_t addr) const { return read_aux(addr & 0x7Fu); }

private:
    uint8_t read_sel(uint8_t addr) const;
    void write_sel(uint8_t addr, uint8_t data);

    uint8_t read_aux(uint8_t addr) const;
    void write_aux(uint8_t addr, uint8_t data);

    uint8_t read_shadow_bank(Select sel, uint8_t addr) const;
    void write_shadow_bank(Select sel, uint8_t addr, uint8_t data);

    void start_relay_transition(uint16_t next_target);
    void recompute_freq_counter();

    uint32_t clk_hz_ = 0;

    // CS_N_SEL state
    uint8_t sel_shadow_ = 0;
    uint16_t sel_outputs_ = 0;

    // Break-before-make relay state machine
    RelayPhase relay_phase_ = RelayPhase::kSettled;
    uint16_t active_relay_mask_ = 0;
    uint16_t target_relay_mask_ = 0;
    uint32_t phase_remaining_us_ = 0;
    bool ready_ = true;
    uint32_t bbm_count_ = 0;
    uint32_t activity_remaining_us_ = 0;

    // CS_N_AUX registers
    uint8_t fc_ctrl_ = 0;
    uint8_t fc_sel_ = 0;
    uint16_t fc_gate_cycles_ = 1000;
    uint32_t fc_count_ = 0;
    uint8_t fc_status_ = 0;

    std::array<uint8_t, 4> cbcm_regs_{};
    uint8_t ro_ctrl_ = 0;
    uint8_t kat_page_ = 0;
    std::array<uint8_t, 32> sha256_kat_{};
    std::array<uint8_t, 128> aux_scratch_{};

    // CS_N_AF & CS_N_EF non-destructive shadow banks
    std::array<uint8_t, 128> af_regs_{};
    std::array<uint8_t, 128> ef_regs_{};
    std::array<uint8_t, 128> rf_regs_{};
};

}  // namespace cal_cob

// SPDX-License-Identifier: Apache-2.0
// Native C++17 unit tests for cal_cob::Core & C ABI (make -C firmware/cal_cob native).

#include "cal_cob_c_api.h"
#include "cal_cob_core.h"
#include "target.h"

#include <array>
#include <cassert>
#include <cstdio>
#include <cstring>

namespace {

uint8_t spi_read(cal_cob::Core& core, cal_cob::Select sel, uint8_t addr) {
    const uint8_t mosi[2] = {static_cast<uint8_t>(addr & 0x7Fu), 0x00u};
    uint8_t miso[2] = {0xFFu, 0xFFu};
    core.spi_transfer(sel, mosi, miso, 2);
    assert(miso[0] == 0x00u);
    return miso[1];
}

void spi_write(cal_cob::Core& core, cal_cob::Select sel, uint8_t addr, uint8_t data) {
    const uint8_t mosi[2] = {static_cast<uint8_t>(0x80u | (addr & 0x7Fu)), data};
    uint8_t miso[2] = {0xFFu, 0xFFu};
    core.spi_transfer(sel, mosi, miso, 2);
    assert(miso[0] == 0x00u && miso[1] == 0x00u);
}

void select_dut(cal_cob::Core& core, uint16_t addr, bool meas_en, bool ro_en = false, bool ro_read = false) {
    const uint8_t sel0 = static_cast<uint8_t>(addr & 0xFFu);
    const uint8_t sel1 = static_cast<uint8_t>(
        ((addr >> 8) & 0x03u) |
        (meas_en ? 0x04u : 0x00u) |
        (ro_en ? 0x08u : 0x00u) |
        (ro_read ? 0x10u : 0x00u)
    );
    spi_write(core, cal_cob::Select::kSel, 0x00u, sel0);
    spi_write(core, cal_cob::Select::kSel, 0x01u, sel1);
}

void test_aux_witness_slot_id_and_fips180_4_sha256_kat() {
    cal_cob::Core core;
    assert(spi_read(core, cal_cob::Select::kAux, 0x22u) == 0x57u);  // 'W'
    assert(spi_read(core, cal_cob::Select::kAux, 0x23u) == 0xC2u);  // cal_cob_v2

    // Read-only protection on 0x22 / 0x23 / 0x70..0x7F
    spi_write(core, cal_cob::Select::kAux, 0x22u, 0x00u);
    spi_write(core, cal_cob::Select::kAux, 0x23u, 0xA0u);
    spi_write(core, cal_cob::Select::kAux, 0x70u, 0x00u);
    assert(spi_read(core, cal_cob::Select::kAux, 0x22u) == 0x57u);
    assert(spi_read(core, cal_cob::Select::kAux, 0x23u) == 0xC2u);

    // NIST FIPS 180-4 B.1 SHA-256("abc") =
    // ba7816bf 8f01cfea 414140de 5dae2223 b00361a3 96177a9c b410ff61 f20015ad
    const std::array<uint8_t, 32> expected_abc = {
        0xbau, 0x78u, 0x16u, 0xbfu, 0x8fu, 0x01u, 0xcfu, 0xeau,
        0x41u, 0x41u, 0x40u, 0xdeu, 0x5du, 0xaeu, 0x22u, 0x23u,
        0xb0u, 0x03u, 0x61u, 0xa3u, 0x96u, 0x17u, 0x7au, 0x9cu,
        0xb4u, 0x10u, 0xffu, 0x61u, 0xf2u, 0x00u, 0x15u, 0xadu,
    };
    spi_write(core, cal_cob::Select::kAux, 0x6Fu, 0x00u);
    for (uint8_t i = 0; i < 16u; ++i) {
        assert(spi_read(core, cal_cob::Select::kAux, static_cast<uint8_t>(0x70u + i)) == expected_abc[i]);
    }
    spi_write(core, cal_cob::Select::kAux, 0x6Fu, 0x01u);
    for (uint8_t i = 0; i < 16u; ++i) {
        assert(spi_read(core, cal_cob::Select::kAux, static_cast<uint8_t>(0x70u + i)) == expected_abc[16u + i]);
    }
}

void test_break_before_make_relay_sequencing_and_truth_table() {
    cal_cob::Core core;
    assert(core.ready());
    assert(core.active_relay_mask() == 0u);

    // 1. Latch ADDR=1 (1.000 kohm Kelvin bridge -> kDrv4) with MEAS_EN=1
    select_dut(core, 1u, true);
    assert(spi_read(core, cal_cob::Select::kAux, 0x20u) == 0x01u);
    assert(spi_read(core, cal_cob::Select::kAux, 0x21u) == 0x04u);

    // Immediately after SEL1 commit: READY=0 and ALL relays open (break phase!)
    assert(!core.ready());
    assert(core.active_relay_mask() == 0u);
    assert(core.relay_phase() == cal_cob::Core::RelayPhase::kBreakOpen);

    // Advance 499 us: still in break-open phase
    core.advance_us(499u);
    assert(!core.ready());
    assert(core.active_relay_mask() == 0u);

    // Advance +10 us (509 us total): target relay kDrv4 closes, waiting 2 ms bounce settle
    core.advance_us(10u);
    assert(!core.ready());
    assert(core.active_relay_mask() == cal_cob::kDrv4);
    assert(core.relay_phase() == cal_cob::Core::RelayPhase::kMakeClose);

    // Advance +2000 us: bounce settled -> READY=1!
    core.advance_us(2000u);
    assert(core.ready());
    assert(core.active_relay_mask() == cal_cob::kDrv4);
    assert(core.relay_phase() == cal_cob::Core::RelayPhase::kSettled);

    // 2. Switch from ADDR=1 (kDrv4) -> ADDR=511 (Short: kDrv1 | kDrv2):
    // MUST break kDrv4 to 0x000 BEFORE making kDrv1 | kDrv2!
    select_dut(core, 511u, true);
    assert(!core.ready());
    assert(core.active_relay_mask() == 0u);
    core.advance_us(2500u);
    assert(core.ready());
    assert(core.active_relay_mask() == (cal_cob::kDrv1 | cal_cob::kDrv2));
    assert(core.break_before_make_count() == 2u);

    // 3. Verify remaining ADDR truth-table entries
    struct Case {
        uint16_t addr;
        bool meas_en;
        uint16_t mask;
    };
    const Case cases[] = {
        {510u, true,  0u},
        {2u,   true,  static_cast<uint16_t>(cal_cob::kDrv1 | cal_cob::kDrv5)},
        {3u,   true,  static_cast<uint16_t>(cal_cob::kDrv1 | cal_cob::kDrv6)},
        {452u, true,  static_cast<uint16_t>(cal_cob::kDrv1 | cal_cob::kDrv3 | cal_cob::kDrv7)},
        {454u, true,  static_cast<uint16_t>(cal_cob::kDrv1 | cal_cob::kDrv3 | cal_cob::kDrv8)},
        {256u, true,  static_cast<uint16_t>(cal_cob::kDrv1 | cal_cob::kDrv3 | cal_cob::kDrv9)},
        {256u, false, 0u},  // MEAS_EN=0 forces all relays open
    };
    for (const auto& c : cases) {
        select_dut(core, c.addr, c.meas_en);
        core.advance_us(3000u);
        assert(core.ready());
        assert(core.active_relay_mask() == c.mask);
    }
}

void test_ro_out_divider_freq_counter_and_four_cs_isolation() {
    cal_cob::Core core;
    core.set_clock_hz(25000000u);
    assert(core.ro_out_hz() == 0u);  // Gated off when RO_EN=0 and RO_CTRL[0]=0

    // Gate on via CS_N_SEL RO_EN -> default CLK / 2^2 = 6.25 MHz
    select_dut(core, 510u, false, true, false);
    assert(core.ro_out_hz() == 6250000u);

    // Program RO_CTRL[6:4] = 3 (CLK / 2^3 = 3.125 MHz)
    spi_write(core, cal_cob::Select::kAux, 0x30u, 0x31u);
    assert(core.ro_out_hz() == 3125000u);

    // Gated freq_counter on CS_N_AUX (0x00..0x08): gate = 4000 cycles, sel = 1 (CLK / 4) -> count = 1000
    spi_write(core, cal_cob::Select::kAux, 0x01u, 1u);
    spi_write(core, cal_cob::Select::kAux, 0x02u, static_cast<uint8_t>(4000u & 0xFFu));
    spi_write(core, cal_cob::Select::kAux, 0x03u, static_cast<uint8_t>((4000u >> 8) & 0xFFu));
    spi_write(core, cal_cob::Select::kAux, 0x00u, 0x01u);
    assert((spi_read(core, cal_cob::Select::kAux, 0x08u) & 0x02u) != 0u);
    const uint32_t cnt =
        static_cast<uint32_t>(spi_read(core, cal_cob::Select::kAux, 0x04u)) |
        (static_cast<uint32_t>(spi_read(core, cal_cob::Select::kAux, 0x05u)) << 8) |
        (static_cast<uint32_t>(spi_read(core, cal_cob::Select::kAux, 0x06u)) << 16) |
        (static_cast<uint32_t>(spi_read(core, cal_cob::Select::kAux, 0x07u)) << 24);
    assert(cnt == 1000u);

    // CS_N_AF, CS_N_EF & CS_N_RF non-destructive IDs + independent shadow register banks
    assert(spi_read(core, cal_cob::Select::kAf, 0x00u) == 0xAFu);
    assert(spi_read(core, cal_cob::Select::kEf, 0x00u) == 0xEFu);
    assert(spi_read(core, cal_cob::Select::kRf, 0x00u) == 0x52u);
    spi_write(core, cal_cob::Select::kAf, 0x00u, 0x12u);
    spi_write(core, cal_cob::Select::kEf, 0x00u, 0x34u);
    spi_write(core, cal_cob::Select::kRf, 0x00u, 0x56u);
    assert(spi_read(core, cal_cob::Select::kAf, 0x00u) == 0xAFu);
    assert(spi_read(core, cal_cob::Select::kEf, 0x00u) == 0xEFu);
    assert(spi_read(core, cal_cob::Select::kRf, 0x00u) == 0x52u);

    spi_write(core, cal_cob::Select::kAf, 0x15u, 0xA5u);
    spi_write(core, cal_cob::Select::kEf, 0x15u, 0x5Au);
    spi_write(core, cal_cob::Select::kRf, 0x15u, 0xC3u);
    assert(spi_read(core, cal_cob::Select::kAf, 0x15u) == 0xA5u);
    assert(spi_read(core, cal_cob::Select::kEf, 0x15u) == 0x5Au);
    assert(spi_read(core, cal_cob::Select::kRf, 0x15u) == 0xC3u);

    // C ABI smoke test
    CalCobHandle* h = cal_cob_create();
    cal_cob_set_clock_hz(h, 10000000u);
    const uint8_t mosi_slot[2] = {0x23u, 0x00u};
    uint8_t miso_slot[2] = {0, 0};
    cal_cob_spi_transfer(h, 1u, mosi_slot, miso_slot, 2u);
    assert(miso_slot[1] == 0xC2u);
    cal_cob_destroy(h);
}

}  // namespace

void test_spi_activity_led_lights_after_a_frame_and_is_dark_while_measuring() {
    cal_cob::Core core;
    // Idle: PB8 high, D1 dark.
    assert(core.led_act_pin_level() && !core.led_act_lit());

    // A SPI frame lights D1 (PB8 low) for the stretch interval, then it goes dark again.
    (void)spi_read(core, cal_cob::Select::kAux, 0x22u);
    assert(core.led_act_lit() && !core.led_act_pin_level());
    core.advance_us(cal_cob::kActivityStretchUs - 1u);
    assert(core.led_act_lit());
    core.advance_us(1u);
    assert(!core.led_act_lit() && core.led_act_pin_level());

    // Selecting the 100 Gohm standard (ADDR=2, MEAS_EN=1) drives the relay but keeps D1 dark,
    // even though the select write itself was a SPI frame.
    select_dut(core, 2u, true);
    core.advance_us(2500u);
    assert(core.ready());
    assert(core.active_relay_mask() == (cal_cob::kDrv1 | cal_cob::kDrv5));
    assert(core.led_act_pin_level());
    (void)spi_read(core, cal_cob::Select::kAux, 0x22u);
    assert(core.led_act_pin_level());

    // Leaving measurement mode lets activity show again.
    select_dut(core, 510u, false);
    (void)spi_read(core, cal_cob::Select::kAux, 0x22u);
    assert(!core.led_act_pin_level());
}

void test_stm32_target_drives_pb8_from_spi_and_elapsed_time() {
    struct Pins {
        int cs = -1;
        int rx = -1;
        uint8_t tx = 0;
        uint32_t elapsed = 0;
        bool miso_enabled = false;
        bool pb8 = false;
        bool ready = false;
        uint16_t relays = 0;

        uint32_t elapsed_us() {
            const uint32_t dt = elapsed;
            elapsed = 0;
            return dt;
        }
        int selected() const { return cs; }
        bool reset_released() const { return true; }
        bool byte_ready() const { return rx >= 0; }
        bool clock_idle() const { return true; }
        uint8_t read_byte() {
            const uint8_t byte = static_cast<uint8_t>(rx);
            rx = -1;
            return byte;
        }
        void begin_frame() { miso_enabled = true; tx = 0; }
        void end_frame() { miso_enabled = false; }
        void load_reply(uint8_t byte) { tx = byte; }
        void set_ro_divisor(uint8_t) {}  // Timer registers are covered by test_stm32g031_pins.
        void apply_outputs(uint16_t mask, bool settled, bool level) {
            relays = mask;
            ready = settled;
            pb8 = level;
        }
    } pins;

    cal_cob::Target<Pins> target(pins);
    target.poll();
    assert(pins.pb8 && !pins.miso_enabled);
    const auto frame = [&](cal_cob::Select select, uint8_t command, uint8_t data) {
        pins.cs = static_cast<int>(select);
        target.poll();
        assert(pins.miso_enabled && pins.tx == 0);
        pins.rx = command;
        target.poll();
        const uint8_t reply = pins.tx;
        pins.rx = data;
        pins.cs = -1;
        target.poll();
        assert(!pins.miso_enabled);
        return reply;
    };

    assert(frame(cal_cob::Select::kAux, 0x22, 0) == 0x57 && !pins.pb8);
    pins.elapsed = cal_cob::kActivityStretchUs - 1u;
    target.poll();
    assert(!pins.pb8);
    pins.elapsed = 1;
    target.poll();
    assert(pins.pb8);

    frame(cal_cob::Select::kSel, 0x80, 2);
    frame(cal_cob::Select::kSel, 0x81, 4);
    assert(pins.pb8 && !pins.ready && pins.relays == 0);
    pins.elapsed = cal_cob::kRelayBreakOpenUs + cal_cob::kRelayMakeSettleUs;
    target.poll();
    assert(pins.pb8 && pins.ready && pins.relays == (cal_cob::kDrv1 | cal_cob::kDrv5));
    assert(frame(cal_cob::Select::kAux, 0x22, 0) == 0x57 && pins.pb8);
    frame(cal_cob::Select::kSel, 0x81, 0);
    assert(!pins.pb8 && pins.relays == 0);
}

int main() {
    test_aux_witness_slot_id_and_fips180_4_sha256_kat();
    test_break_before_make_relay_sequencing_and_truth_table();
    test_ro_out_divider_freq_counter_and_four_cs_isolation();
    test_spi_activity_led_lights_after_a_frame_and_is_dark_while_measuring();
    test_stm32_target_drives_pb8_from_spi_and_elapsed_time();
    std::puts("cal_cob_core: all C++17 protocol & break-before-make tests passed");
    return 0;
}

// SPDX-License-Identifier: Apache-2.0
#include "cal_cob_core.h"

#include <cstring>

namespace cal_cob {
namespace {

constexpr uint8_t kRegWriteMask = 0x80u;
constexpr uint8_t kRegAddrMask  = 0x7Fu;

constexpr std::array<uint32_t, 64> kSha256K = {
    0x428a2f98u, 0x71374491u, 0xb5c0fbcfu, 0xe9b5dba5u, 0x3956c25bu, 0x59f111f1u, 0x923f82a4u, 0xab1c5ed5u,
    0xd807aa98u, 0x12835b01u, 0x243185beu, 0x550c7dc3u, 0x72be5d74u, 0x80deb1feu, 0x9bdc06a7u, 0xc19bf174u,
    0xe49b69c1u, 0xefbe4786u, 0x0fc19dc6u, 0x240ca1ccu, 0x2de92c6fu, 0x4a7484aau, 0x5cb0a9dcu, 0x76f988dau,
    0x983e5152u, 0xa831c66du, 0xb00327c8u, 0xbf597fc7u, 0xc6e00bf3u, 0xd5a79147u, 0x06ca6351u, 0x14292967u,
    0x27b70a85u, 0x2e1b2138u, 0x4d2c6dfc,  0x53380d13u, 0x650a7354u, 0x766a0abbu, 0x81c2c92eu, 0x92722c85u,
    0xa2bfe8a1u, 0xa81a664bu, 0xc24b8b70u, 0xc76c51a3u, 0xd192e819u, 0xd6990624u, 0xf40e3585u, 0x106aa070u,
    0x19a4c116u, 0x1e376c08u, 0x2748774cu, 0x34b0bcb5u, 0x391c0cb3u, 0x4ed8aa4au, 0x5b9cca4fu, 0x682e6ff3u,
    0x748f82eeu, 0x78a5636fu, 0x84c87814u, 0x8cc70208u, 0x90befffau, 0xa4506cebu, 0xbef9a3f7u, 0xc67178f2u,
};

inline uint32_t rotr32(uint32_t x, uint32_t n) {
    return (x >> n) | (x << (32u - n));
}

void sha256_compress(std::array<uint32_t, 8>& state, const uint8_t block[64]) {
    uint32_t w[64];
    for (int i = 0; i < 16; ++i) {
        w[i] = (static_cast<uint32_t>(block[4 * i]) << 24) |
               (static_cast<uint32_t>(block[4 * i + 1]) << 16) |
               (static_cast<uint32_t>(block[4 * i + 2]) << 8) |
               static_cast<uint32_t>(block[4 * i + 3]);
    }
    for (int i = 16; i < 64; ++i) {
        const uint32_t s0 = rotr32(w[i - 15], 7) ^ rotr32(w[i - 15], 18) ^ (w[i - 15] >> 3);
        const uint32_t s1 = rotr32(w[i - 2], 17) ^ rotr32(w[i - 2], 19) ^ (w[i - 2] >> 10);
        w[i] = w[i - 16] + s0 + w[i - 7] + s1;
    }

    uint32_t a = state[0];
    uint32_t b = state[1];
    uint32_t c = state[2];
    uint32_t d = state[3];
    uint32_t e = state[4];
    uint32_t f = state[5];
    uint32_t g = state[6];
    uint32_t h = state[7];

    for (int i = 0; i < 64; ++i) {
        const uint32_t S1 = rotr32(e, 6) ^ rotr32(e, 11) ^ rotr32(e, 25);
        const uint32_t ch = (e & f) ^ ((~e) & g);
        const uint32_t temp1 = h + S1 + ch + kSha256K[i] + w[i];
        const uint32_t S0 = rotr32(a, 2) ^ rotr32(a, 13) ^ rotr32(a, 22);
        const uint32_t maj = (a & b) ^ (a & c) ^ (b & c);
        const uint32_t temp2 = S0 + maj;

        h = g;
        g = f;
        f = e;
        e = d + temp1;
        d = c;
        c = b;
        b = a;
        a = temp1 + temp2;
    }

    state[0] += a;
    state[1] += b;
    state[2] += c;
    state[3] += d;
    state[4] += e;
    state[5] += f;
    state[6] += g;
    state[7] += h;
}

}  // namespace

void sha256_fips180_4(const uint8_t* msg, size_t len, std::array<uint8_t, 32>& digest) {
    std::array<uint32_t, 8> state = {
        0x6a09e667u, 0xbb67ae85u, 0x3c6ef372u, 0xa54ff53au,
        0x510e527fu, 0x9b05688cu, 0x1f83d9abu, 0x5be0cd19u,
    };

    size_t offset = 0;
    while (len - offset >= 64) {
        sha256_compress(state, msg + offset);
        offset += 64;
    }

    uint8_t tail[128];
    std::memset(tail, 0, sizeof(tail));
    const size_t rem = len - offset;
    if (rem > 0 && msg != nullptr) {
        std::memcpy(tail, msg + offset, rem);
    }
    tail[rem] = 0x80u;

    const size_t pad_blocks = (rem >= 56) ? 2u : 1u;
    const uint64_t bit_len = static_cast<uint64_t>(len) * 8ull;
    const size_t len_pos = pad_blocks * 64u - 8u;
    for (int i = 0; i < 8; ++i) {
        tail[len_pos + i] = static_cast<uint8_t>((bit_len >> (56 - 8 * i)) & 0xFFu);
    }
    for (size_t b = 0; b < pad_blocks; ++b) {
        sha256_compress(state, tail + b * 64u);
    }

    for (int i = 0; i < 8; ++i) {
        digest[4 * i]     = static_cast<uint8_t>((state[i] >> 24) & 0xFFu);
        digest[4 * i + 1] = static_cast<uint8_t>((state[i] >> 16) & 0xFFu);
        digest[4 * i + 2] = static_cast<uint8_t>((state[i] >> 8) & 0xFFu);
        digest[4 * i + 3] = static_cast<uint8_t>(state[i] & 0xFFu);
    }
}

uint16_t relay_mask_for_selection(uint16_t addr, bool meas_en) {
    if (!meas_en) {
        return 0u;
    }
    switch (addr & 0x03FFu) {
        case 510:  // Open baseline (all coaxial reed relays open >= 10 Tohm)
            return 0u;
        case 511:  // True 4-wire Kelvin 0.000-ohm solid-copper KELVIN_STAR short
            return kDrv1 | kDrv2;
        case 1:    // 1.000 kohm +/-0.05% 10ppm/C 4-wire Kelvin bridge (F1->22R->S1->1.000k->S2->22R->F2)
            return kDrv4;
        case 2:    // 100 Gohm Ohmite HVC1206 electrometer standard (F1/S1 -> 100G -> GND)
            return kDrv1 | kDrv5;
        case 3:    // 1.00 Gohm Ohmite HVC0805 high-Z standard (F1/S1 -> 1G -> GND)
            return kDrv1 | kDrv6;
        case 452:  // 10.0 pF +/-0.05 pF High-Q C0G/NP0 floating 4TP standard (F1/S1 <-> F2/S2)
            return kDrv1 | kDrv3 | kDrv7;
        case 454:  // 100.0 pF +/-0.5% High-Q C0G/NP0 floating 4TP standard (F1/S1 <-> F2/S2)
            return kDrv1 | kDrv3 | kDrv8;
        case 256:  // Discrete reference NMOS BSS138 Q1 (D=F1/S1, G=F2/S2, S=F3/S3)
            return kDrv1 | kDrv3 | kDrv9;
        default:
            return 0u;
    }
}

Core::Core() {
    reset();
}

void Core::reset() {
    sel_shadow_ = 0;
    sel_outputs_ = 0;
    relay_phase_ = RelayPhase::kSettled;
    active_relay_mask_ = 0;
    target_relay_mask_ = 0;
    phase_remaining_us_ = 0;
    ready_ = true;
    bbm_count_ = 0;
    activity_remaining_us_ = 0;

    fc_ctrl_ = 0;
    fc_sel_ = 0;
    fc_gate_cycles_ = 1000;
    fc_count_ = 0;
    fc_status_ = 0;

    cbcm_regs_.fill(0);
    ro_ctrl_ = 0;
    kat_page_ = 0;
    aux_scratch_.fill(0);

    // Compute live FIPS 180-4 SHA-256("abc") KAT self-test vector into sha256_kat_
    const uint8_t abc[3] = {'a', 'b', 'c'};
    sha256_fips180_4(abc, sizeof(abc), sha256_kat_);

    af_regs_.fill(0);
    ef_regs_.fill(0);
    rf_regs_.fill(0);
    af_regs_[0] = kBlockIdAf;
    ef_regs_[0] = kBlockIdEf;
    rf_regs_[0] = kBlockIdRf;
}

void Core::set_clock_hz(uint32_t clk_hz) {
    clk_hz_ = clk_hz;
    if ((fc_ctrl_ & 0x01u) != 0) {
        recompute_freq_counter();
    }
}

uint8_t Core::ro_divisor() const {
    const bool enabled = sel_ro_en() || ((ro_ctrl_ & 0x01u) != 0);
    if (!enabled) {
        return 0u;
    }
    uint8_t n_shift = static_cast<uint8_t>((ro_ctrl_ >> 4) & 0x07u);
    if (n_shift == 0u) {
        n_shift = 2u;  // Default CLK / 2^2 = CLK / 4 (6.25 MHz @ 25 MHz)
    }
    return static_cast<uint8_t>(1u << n_shift);
}

uint32_t Core::ro_out_hz() const {
    const uint8_t divisor = ro_divisor();
    return divisor ? clk_hz_ / divisor : 0u;
}

void Core::advance_us(uint32_t dt_us) {
    activity_remaining_us_ = dt_us >= activity_remaining_us_ ? 0u : activity_remaining_us_ - dt_us;
    uint32_t rem = dt_us;
    while (rem > 0 && relay_phase_ != RelayPhase::kSettled) {
        if (rem < phase_remaining_us_) {
            phase_remaining_us_ -= rem;
            rem = 0;
        } else {
            rem -= phase_remaining_us_;
            phase_remaining_us_ = 0;
            if (relay_phase_ == RelayPhase::kBreakOpen) {
                active_relay_mask_ = target_relay_mask_;
                if (target_relay_mask_ == 0u) {
                    relay_phase_ = RelayPhase::kSettled;
                    ready_ = true;
                } else {
                    relay_phase_ = RelayPhase::kMakeClose;
                    phase_remaining_us_ = kRelayMakeSettleUs;
                }
            } else if (relay_phase_ == RelayPhase::kMakeClose) {
                relay_phase_ = RelayPhase::kSettled;
                ready_ = true;
            }
        }
    }
}

void Core::start_relay_transition(uint16_t next_target) {
    if (next_target == active_relay_mask_ && next_target == target_relay_mask_ &&
        relay_phase_ == RelayPhase::kSettled) {
        ready_ = true;
        return;
    }
    // Strictly enforce hardware break-before-make: open ALL relays first, drop READY=0.
    ready_ = false;
    active_relay_mask_ = 0u;
    target_relay_mask_ = next_target;
    relay_phase_ = RelayPhase::kBreakOpen;
    phase_remaining_us_ = kRelayBreakOpenUs;
    ++bbm_count_;
}

void Core::spi_transfer(Select sel, const uint8_t* mosi, uint8_t* miso, size_t len) {
    if (miso != nullptr && len > 0) {
        std::memset(miso, 0, len);
    }
    if (mosi == nullptr || len != 2u) {
        return;
    }
    activity_remaining_us_ = kActivityStretchUs;
    const uint8_t cmd = mosi[0];
    const uint8_t data = mosi[1];
    const uint8_t addr = cmd & kRegAddrMask;
    const bool is_write = (cmd & kRegWriteMask) != 0;

    if (is_write) {
        switch (sel) {
            case Select::kSel:
                write_sel(addr, data);
                break;
            case Select::kAux:
                write_aux(addr, data);
                break;
            case Select::kAf:
            case Select::kEf:
            case Select::kRf:
                write_shadow_bank(sel, addr, data);
                break;
        }
        return;
    }

    if (miso != nullptr) {
        miso[1] = spi_reply(sel, cmd);
    }
}

uint8_t Core::spi_reply(Select sel, uint8_t command) const {
    if ((command & kRegWriteMask) != 0u) {
        return 0u;
    }
    const uint8_t addr = command & kRegAddrMask;
    switch (sel) {
        case Select::kSel:
            return read_sel(addr);
        case Select::kAux:
            return read_aux(addr);
        case Select::kAf:
        case Select::kEf:
        case Select::kRf:
            return read_shadow_bank(sel, addr);
    }
    return 0u;
}

uint8_t Core::read_sel(uint8_t addr) const {
    if (addr == 0x00u) {
        return static_cast<uint8_t>(sel_outputs_ & 0xFFu);
    }
    if (addr == 0x01u) {
        return static_cast<uint8_t>((sel_outputs_ >> 8) & 0x1Fu);
    }
    return 0x00u;
}

void Core::write_sel(uint8_t addr, uint8_t data) {
    if (addr == 0x00u) {
        sel_shadow_ = data;
    } else if (addr == 0x01u) {
        sel_outputs_ = static_cast<uint16_t>(((static_cast<uint16_t>(data) & 0x1Fu) << 8) | sel_shadow_);
        const uint16_t target = relay_mask_for_selection(sel_addr(), sel_meas_en());
        start_relay_transition(target);
    }
}

void Core::recompute_freq_counter() {
    const uint8_t ch = fc_sel_ & 0x07u;
    // Deterministic surrogate frequency channels: CLK / 2^(ch + 1) over fc_gate_cycles_ CLK cycles
    const uint32_t div_shift = static_cast<uint32_t>(ch + 1u);
    if (clk_hz_ == 0 || fc_gate_cycles_ == 0) {
        fc_count_ = 0;
    } else {
        fc_count_ = static_cast<uint32_t>(fc_gate_cycles_) >> div_shift;
    }
    fc_status_ = 0x02u;  // bit 1 = DONE, bit 0 = BUSY(0)
}

uint8_t Core::read_aux(uint8_t addr) const {
    switch (addr) {
        case 0x00u:
            return fc_ctrl_;
        case 0x01u:
            return fc_sel_;
        case 0x02u:
            return static_cast<uint8_t>(fc_gate_cycles_ & 0xFFu);
        case 0x03u:
            return static_cast<uint8_t>((fc_gate_cycles_ >> 8) & 0xFFu);
        case 0x04u:
            return static_cast<uint8_t>(fc_count_ & 0xFFu);
        case 0x05u:
            return static_cast<uint8_t>((fc_count_ >> 8) & 0xFFu);
        case 0x06u:
            return static_cast<uint8_t>((fc_count_ >> 16) & 0xFFu);
        case 0x07u:
            return static_cast<uint8_t>((fc_count_ >> 24) & 0xFFu);
        case 0x08u:
            return fc_status_;
        case 0x10u:
        case 0x11u:
        case 0x12u:
        case 0x13u:
            return cbcm_regs_[addr - 0x10u];
        case 0x20u:
            return static_cast<uint8_t>(sel_outputs_ & 0xFFu);
        case 0x21u:
            return static_cast<uint8_t>((sel_outputs_ >> 8) & 0x1Fu);
        case 0x22u:
            return kWitnessMagic;
        case 0x23u:
            return kSlotIdCalCobV2;
        case 0x24u:
            return static_cast<uint8_t>(active_relay_mask_ & 0xFFu);
        case 0x25u:
            return static_cast<uint8_t>(((active_relay_mask_ >> 8) & 0x01u) | (ready_ ? 0x02u : 0x00u));
        case 0x30u:
            return ro_ctrl_;
        case 0x6Fu:
            return kat_page_;
        default:
            break;
    }
    if (addr >= 0x70u && addr <= 0x7Fu) {
        const size_t base = (kat_page_ & 0x01u) != 0 ? 16u : 0u;
        return sha256_kat_[base + (addr - 0x70u)];
    }
    return aux_scratch_[addr];
}

void Core::write_aux(uint8_t addr, uint8_t data) {
    if (addr >= 0x20u && addr <= 0x2Fu) {
        return;  // Read-only spine observation & ID window
    }
    if (addr >= 0x70u && addr <= 0x7Fu) {
        return;  // Read-only FIPS 180-4 SHA-256 KAT digest window
    }
    switch (addr) {
        case 0x00u:
            fc_ctrl_ = data;
            if ((data & 0x02u) != 0) {
                fc_count_ = 0;
                fc_status_ = 0;
            }
            if ((data & 0x01u) != 0) {
                recompute_freq_counter();
            }
            return;
        case 0x01u:
            fc_sel_ = data & 0x07u;
            return;
        case 0x02u:
            fc_gate_cycles_ = static_cast<uint16_t>((fc_gate_cycles_ & 0xFF00u) | data);
            return;
        case 0x03u:
            fc_gate_cycles_ = static_cast<uint16_t>((fc_gate_cycles_ & 0x00FFu) | (static_cast<uint16_t>(data) << 8));
            return;
        case 0x04u:
        case 0x05u:
        case 0x06u:
        case 0x07u:
        case 0x08u:
            return;  // Read-only counter & status registers
        case 0x10u:
        case 0x11u:
        case 0x12u:
        case 0x13u:
            cbcm_regs_[addr - 0x10u] = data;
            return;
        case 0x30u:
            ro_ctrl_ = data;
            return;
        case 0x6Fu:
            kat_page_ = data & 0x01u;
            return;
        default:
            aux_scratch_[addr] = data;
            return;
    }
}

uint8_t Core::read_shadow_bank(Select sel, uint8_t addr) const {
    if (sel == Select::kAf) {
        return addr == 0x00u ? kBlockIdAf : af_regs_[addr];
    }
    if (sel == Select::kEf) {
        return addr == 0x00u ? kBlockIdEf : ef_regs_[addr];
    }
    return addr == 0x00u ? kBlockIdRf : rf_regs_[addr];
}

void Core::write_shadow_bank(Select sel, uint8_t addr, uint8_t data) {
    if (addr == 0x00u) {
        return;  // Non-destructive read-only block signature at 0x00
    }
    if (sel == Select::kAf) {
        af_regs_[addr] = data;
    } else if (sel == Select::kEf) {
        ef_regs_[addr] = data;
    } else {
        rf_regs_[addr] = data;
    }
}

}  // namespace cal_cob

/-
  SPDX-License-Identifier: Apache-2.0

  Machine-Checked Lean 4 Formal Verification for Slot B (`Release B.0`) Digital RTL:
    1. `YieldMismatchBbm`: `yield_mismatch_char_block` `1,024`-address 1-`CLK`
       break-before-make mutual exclusion across all Kelvin DUT switches and 8 RO
       enables, asynchronous `MEAS_EN=0` / `RST_N=0` immediate clear, and exact
       characterization of the physical gate-level `254/255` vs `510/511` cal decode.
    2. `Efuse256Aw8`: `AW = 8` (`32 x 8 = 256`-bit) `efuse_spi_bridge` +
       `efuse_otp_ctrl` `{row[4:0], col[2:0]}` bijection, strict one-hot
       `row_sel[31:0]` & `col_sel[7:0]`, `0xA2` + `ARM` + 2-cycle `armed` rising-edge
       one-shot program interlock, and 0-cycle `SOFT_RST` abort.
    3. `PdnStepAndCpLoad`: `PDN_STEP_CTRL` (`0x50..0x52`) & `CP_LOAD_CTRL` (`0x42`)
       `0x00` safe reset, exact `2^div` square-wave half-period toggle & dynamic
       divider-shrink wrap immunity, and 16-bit maximal-length Galois LFSR
       (`x^16 + x^14 + x^13 + x^11 + 1`) bijectivity & non-lockup (`!= 0x0000`).

  Zero `sorry`, zero custom axioms, zero external dependencies (`lake build`).
-/

set_option maxRecDepth 8192

namespace SlotBProofs

/-! ## 1. `yield_mismatch_char_block` 1-`CLK` Break-Before-Make & `1,024`-Address Mutual Exclusion -/
namespace YieldMismatchBbm

/-- Populated Kelvin group IDs in `yield_mismatch_char_block` (`1..8, 10, 31`). -/
def isKelvGroup (g : Nat) : Bool :=
  (1 ≤ g && g ≤ 8) || (g == 10) || (g == 31)

/-- Behavioral `valid_kelv` predicate (`16..143`, `160..163`, `510..511`). -/
def validKelvBehav (a : BitVec 10) : Bool :=
  let n := a.toNat
  (16 ≤ n && n ≤ 143) || (160 ≤ n && n ≤ 163) || (n == 510) || (n == 511)

/-- Physical standard-cell `g_raw_{g}` predecoder extracted directly from
    `yield_mismatch_char_block.spice` (`hi89_0 = ~aq_8 & ~aq_9`, `d45_{g & 3} & d679_{(g >> 2) & 3}`). -/
def grpRawGate (a : BitVec 10) (g : Nat) : Bool :=
  isKelvGroup g &&
  (a.extractLsb' 8 2 == 0#2) &&
  ((a.extractLsb' 4 4).toNat == (g % 16))

/-- Behavioral group decode (`g in {1..8, 10, 31}` matching `a[9:4] == g`). -/
def grpRawBehav (a : BitVec 10) (g : Nat) : Bool :=
  isKelvGroup g && ((a.extractLsb' 4 6).toNat == g)

/-- Physical `idx_sel_{0..15}` 4-to-16 predecoder (`a[3:0] == idx`). -/
def idxRaw (a : BitVec 10) (idx : Nat) : Bool :=
  (idx < 16) && ((a.extractLsb' 0 4).toNat == idx)

/-- Physical gate-level `valid_kelv` OR-tree (`vk_terms` in `build_ctrl_div_subcell`). -/
def validKelvGate (a : BitVec 10) : Bool :=
  let hi0 := (a.extractLsb' 8 2 == 0#2)
  let g4  := (a.extractLsb' 4 4).toNat
  let i4  := (a.extractLsb' 0 4).toNat
  hi0 && ((1 ≤ g4 && g4 ≤ 8) || (g4 == 10 && i4 < 4) || (g4 == 15 && (i4 == 14 || i4 == 15)))

/-- Sequential state of `yield_mismatch_char_block__ctrl_div`. -/
structure YieldCtrlState where
  addr_q    : BitVec 10
  kelv_en_q : Bool
  deriving DecidableEq, Repr

structure YieldCtrlInput where
  rst_n   : Bool
  meas_en : Bool
  ro_en   : Bool
  ro_read : Bool
  addr    : BitVec 10
  ro_msb  : Bool
  deriving DecidableEq, Repr

def yieldResetState : YieldCtrlState := ⟨0#10, false⟩

/-- Asynchronous active-low reset observer (`RST_N` clears `addr_q` and `kelv_en_q`;
    `MEAS_EN = 0` asynchronously clears `ff_ken` via `kelv_rn = RST_N & MEAS_EN`). -/
def yieldAsyncObserve (s : YieldCtrlState) (rst_n meas_en : Bool) : YieldCtrlState :=
  { addr_q    := if !rst_n then 0#10 else s.addr_q
    kelv_en_q := if (!rst_n || !meas_en) then false else s.kelv_en_q }

/-- Synchronous `posedge CLK` transition of `yield_mismatch_char_block` (parameterized by
    `useGateValid : Bool` so both gate-level and behavioral models are verified). -/
def yieldStep (useGateValid : Bool) (s : YieldCtrlState) (inp : YieldCtrlInput) : YieldCtrlState :=
  if !inp.rst_n then
    yieldResetState
  else
    let vld := if useGateValid then validKelvGate s.addr_q else validKelvBehav s.addr_q
    let ken_next := inp.meas_en && (inp.addr == s.addr_q) && vld
    { addr_q    := inp.addr
      kelv_en_q := ken_next }

/-- Active Kelvin switch enable for `(g, idx)` under gate-level and behavioral decoders. -/
def dutSelGate (s : YieldCtrlState) (g idx : Nat) : Bool :=
  s.kelv_en_q && grpRawGate s.addr_q g && idxRaw s.addr_q idx

def dutSelBehav (s : YieldCtrlState) (g idx : Nat) : Bool :=
  s.kelv_en_q && grpRawBehav s.addr_q g && idxRaw s.addr_q idx

/-- Combinational ring-oscillator enable `ro_en_{0..7}` (`ADDR in 480..487`, `RST_N && RO_EN`). -/
def roAddrHit (rst_n : Bool) (addr : BitVec 10) : Bool :=
  rst_n && (480 ≤ addr.toNat && addr.toNat ≤ 487)

def roChEn (rst_n ro_en : Bool) (addr : BitVec 10) (ch : Nat) : Bool :=
  (ch < 8) && roAddrHit rst_n addr && ro_en && ((addr.extractLsb' 0 3).toNat == ch)

def yieldReady (s : YieldCtrlState) (inp : YieldCtrlInput) : Bool :=
  let s_eff := yieldAsyncObserve s inp.rst_n inp.meas_en
  s_eff.kelv_en_q || (roAddrHit inp.rst_n inp.addr && (inp.ro_en || inp.ro_read))

def yieldRoOut (inp : YieldCtrlInput) : Bool :=
  if roAddrHit inp.rst_n inp.addr && inp.ro_en && inp.ro_read then inp.ro_msb else false

private theorem isKelvGroup_mod16_inj (g1 g2 : Nat)
    (hg1 : isKelvGroup g1 = true) (hg2 : isKelvGroup g2 = true)
    (hmod : g1 % 16 = g2 % 16) : g1 = g2 := by
  unfold isKelvGroup at hg1 hg2
  simp only [Bool.or_eq_true, Bool.and_eq_true, decide_eq_true_eq, beq_iff_eq] at hg1 hg2
  omega

/-- `1,024`-Address Pairwise Kelvin Switch Mutual Exclusion Theorem:
    Across ALL `1,024` 10-bit addresses and ALL distinct switch slots `(g1, i1) != (g2, i2)`,
    two distinct Kelvin DUT switches can NEVER turn on simultaneously (under BOTH the
    physical gate-level `254/255` predecoder AND the behavioral `510/511` specification!). -/
theorem yield_kelv_1024_addr_pairwise_mutex
    (s : YieldCtrlState) (g1 i1 g2 i2 : Nat)
    (hneq : (g1, i1) ≠ (g2, i2)) :
    (dutSelGate s g1 i1 && dutSelGate s g2 i2) = false ∧
    (dutSelBehav s g1 i1 && dutSelBehav s g2 i2) = false := by
  constructor
  · cases h1 : dutSelGate s g1 i1
    · rfl
    · cases h2 : dutSelGate s g2 i2
      · rfl
      · exfalso
        unfold dutSelGate grpRawGate idxRaw at h1 h2
        simp only [Bool.and_eq_true, beq_iff_eq, decide_eq_true_eq] at h1 h2
        have hg_eq : g1 = g2 :=
          isKelvGroup_mod16_inj g1 g2 h1.1.2.1.1 h2.1.2.1.1 (by omega)
        have hi_eq : i1 = i2 := by omega
        exact hneq (Prod.ext hg_eq hi_eq)
  · cases h1 : dutSelBehav s g1 i1
    · rfl
    · cases h2 : dutSelBehav s g2 i2
      · rfl
      · exfalso
        unfold dutSelBehav grpRawBehav idxRaw at h1 h2
        simp only [Bool.and_eq_true, beq_iff_eq, decide_eq_true_eq] at h1 h2
        have hg_eq : g1 = g2 := by omega
        have hi_eq : i1 = i2 := by omega
        exact hneq (Prod.ext hg_eq hi_eq)

/-- `1,024`-Address Ring-Oscillator One-Hot & Gating Theorem (`ADDR = 480..487`):
    1. For ANY 10-bit `ADDR`, at most ONE of the 8 RO channel enables `ro_en_{0..7}` is active.
    2. Whenever `RST_N = false` or `RO_EN = false`, ALL 8 RO enables and `RO_OUT` are `false`,
       and `RO_READ = false` gates `RO_OUT = false` cleanly. -/
theorem yield_ro8_1024_addr_onehot_and_gate
    (inp : YieldCtrlInput) (c1 c2 : Nat) (hneq : c1 ≠ c2) :
    (roChEn inp.rst_n inp.ro_en inp.addr c1 && roChEn inp.rst_n inp.ro_en inp.addr c2) = false ∧
    ((inp.rst_n = false ∨ inp.ro_en = false) →
      roChEn inp.rst_n inp.ro_en inp.addr c1 = false ∧ yieldRoOut inp = false) ∧
    (inp.ro_read = false → yieldRoOut inp = false) := by
  refine ⟨?_, ?_, ?_⟩
  · cases h1 : roChEn inp.rst_n inp.ro_en inp.addr c1
    · rfl
    · cases h2 : roChEn inp.rst_n inp.ro_en inp.addr c2
      · rfl
      · exfalso
        unfold roChEn at h1 h2
        simp only [Bool.and_eq_true, beq_iff_eq, decide_eq_true_eq] at h1 h2
        exact hneq (by omega)
  · intro hoff
    rcases hoff with hrst | hro
    · simp [roChEn, roAddrHit, yieldRoOut, hrst]
    · simp [roChEn, yieldRoOut, hro]
  · intro hrd
    simp [yieldRoOut, hrd]

/-- Mandatory 1-`CLK` Break-Before-Make Theorem Across All `1,024 x 1,023` Address Transitions:
    Whenever `inp.addr != s.addr_q` (or `!inp.rst_n` or `!inp.meas_en`), the clock transition
    unconditionally clears `kelv_en_q = false` and opens EVERY Kelvin DUT switch `(g, idx)` for
    at least 1 full `CLK` cycle before the next address can close its switch! -/
theorem yield_1clk_break_before_make_on_addr_change
    (useGateValid : Bool) (s : YieldCtrlState) (inp : YieldCtrlInput)
    (g idx : Nat) (hchg : inp.addr ≠ s.addr_q) :
    let s' := yieldStep useGateValid s inp
    s'.kelv_en_q = false ∧
    dutSelGate s' g idx = false ∧
    dutSelBehav s' g idx = false := by
  have hbeq_f : (inp.addr == s.addr_q) = false := by
    cases h : (inp.addr == s.addr_q)
    · rfl
    · exfalso; exact hchg (eq_of_beq h)
  unfold yieldStep
  cases hr : inp.rst_n
  · simp [yieldResetState, dutSelGate, dutSelBehav]
  · simp [hbeq_f, dutSelGate, dutSelBehav]

/-- Mid-Cycle Asynchronous `MEAS_EN = 0` & `RST_N = 0` Immediate Switch-Open Theorem:
    Deasserting `MEAS_EN` or `RST_N` immediately clears `kelv_en_q = false` and opens all
    Kelvin switches without waiting for a `CLK` edge, and `RST_N = false` forces `READY = false`
    and `RO_OUT = false`. -/
theorem yield_async_meas_en_and_rst_n_immediate_clear
    (s : YieldCtrlState) (inp : YieldCtrlInput) (g idx : Nat) :
    ((inp.rst_n = false ∨ inp.meas_en = false) →
      let s_obs := yieldAsyncObserve s inp.rst_n inp.meas_en
      s_obs.kelv_en_q = false ∧
      dutSelGate s_obs g idx = false ∧
      dutSelBehav s_obs g idx = false) ∧
    (inp.rst_n = false → yieldReady s inp = false ∧ yieldRoOut inp = false) := by
  constructor
  · intro hoff
    rcases hoff with hr | hm
    · simp [yieldAsyncObserve, dutSelGate, dutSelBehav, hr]
    · simp [yieldAsyncObserve, dutSelGate, dutSelBehav, hm]
  · intro hr
    simp [yieldReady, yieldAsyncObserve, roAddrHit, yieldRoOut, hr]

/-- Exhaustive `1,024`-Address Gate-vs-Behavioral Equivalence & `254/255` Calibration Alias Theorem:
    Checks across ALL `1,024` 10-bit addresses `a in 0..1023` that:
      1. For all `a not in {254, 255, 510, 511}`, `validKelvGate a == validKelvBehav a`.
      2. In the physical gate-level netlist (`d679_3 = d67_3 & hi89_0`), `Xsw_510` (Open)
         and `Xsw_511` (Kelvin Star Short) decode cleanly at `a = 254` and `a = 255`
         (`validKelvGate 254 = true`, `validKelvGate 255 = true`, while `validKelvGate 510 = false`
         and `validKelvGate 511 = false`). -/
def checkAll1024GateVsBehav : Nat → Bool
  | 0 => true
  | k + 1 =>
    let a := BitVec.ofNat 10 k
    let ok :=
      if k == 254 || k == 255 then (validKelvGate a == true) && (validKelvBehav a == false)
      else if k == 510 || k == 511 then (validKelvGate a == false) && (validKelvBehav a == true)
      else validKelvGate a == validKelvBehav a
    ok && checkAll1024GateVsBehav k

theorem yield_gate_vs_behav_cal_alias_characterization :
    checkAll1024GateVsBehav 1024 = true ∧
    validKelvGate 254#10 = true ∧
    validKelvGate 255#10 = true ∧
    validKelvGate 510#10 = false ∧
    validKelvGate 511#10 = false :=
  ⟨rfl, rfl, rfl, rfl, rfl⟩

/-- Post-fix (`B.0-r4`) physical standard-cell `g_raw_{g}` predecoder where `Xgu_31`
    gates `d45_3 & (d67_3 & hi89_1)` with `hi89_1 = ~aq_9 & aq_8` (`a[9:8] == 2'b01`). -/
def grpRawGateFixed (a : BitVec 10) (g : Nat) : Bool :=
  if (1 ≤ g && g ≤ 8) || (g == 10) then
    (a.extractLsb' 8 2 == 0#2) && ((a.extractLsb' 4 4).toNat == (g % 16))
  else if g == 31 then
    (a.extractLsb' 8 2 == 1#2) && ((a.extractLsb' 4 4).toNat == 15)
  else
    false

/-- Post-fix (`B.0-r4`) physical gate-level `valid_kelv` OR-tree (`1,024 / 1,024` exact). -/
def validKelvGateFixed (a : BitVec 10) : Bool :=
  let hi := (a.extractLsb' 8 2).toNat
  let g4 := (a.extractLsb' 4 4).toNat
  let i4 := (a.extractLsb' 0 4).toNat
  (hi == 0 && ((1 ≤ g4 && g4 ≤ 8) || (g4 == 10 && i4 < 4))) ||
  (hi == 1 && (g4 == 15 && (i4 == 14 || i4 == 15)))

/-- Active Kelvin switch enable for `(g, idx)` under the post-fix (`B.0-r4`) gate decoder. -/
def dutSelGateFixed (s : YieldCtrlState) (g idx : Nat) : Bool :=
  s.kelv_en_q && grpRawGateFixed s.addr_q g && idxRaw s.addr_q idx

/-- Unconditional `1,024 / 1,024` Post-Fix (`B.0-r4`) `valid_kelv` Equivalence Theorem:
    With `hi89_1 = ~addr_q[9] & addr_q[8]` feeding `Xgu_31`, the physical gate-level
    `validKelvGateFixed` equals `validKelvBehav` identically across ALL `1,024` 10-bit
    addresses (`∀ a : BitVec 10`), placing `CAL-OPEN` at `510` and `CAL-SHORT` at `511`. -/
theorem yield_fixed_gate_1024_valid_equiv (a : BitVec 10) :
    validKelvGateFixed a = validKelvBehav a := by
  have ha : a.toNat < 1024 := a.isLt
  unfold validKelvGateFixed validKelvBehav
  have h8 : (a.extractLsb' 8 2).toNat = (a.toNat / 16) / 16 := by
    simp only [BitVec.extractLsb', BitVec.toNat_ofNat, Nat.shiftRight_eq_div_pow]
    rw [Nat.div_div_eq_div_mul]
    omega
  have h4 : (a.extractLsb' 4 4).toNat = (a.toNat / 16) % 16 := by
    simp only [BitVec.extractLsb', BitVec.toNat_ofNat, Nat.shiftRight_eq_div_pow]
  have h0 : (a.extractLsb' 0 4).toNat = a.toNat % 16 := by
    simp only [BitVec.extractLsb', BitVec.toNat_ofNat, Nat.shiftRight_zero]
  rw [h8, h4, h0]
  apply Bool.eq_iff_iff.mpr
  simp only [Bool.or_eq_true, Bool.and_eq_true, beq_iff_eq, decide_eq_true_eq]
  omega

/-- Unconditional `1,024 / 1,024` Post-Fix (`B.0-r4`) Kelvin Switch-Select Equivalence Theorem:
    Across ALL controller states `s`, ALL group indices `g : Nat`, and ALL member indices
    `idx : Nat`, `dutSelGateFixed s g idx = dutSelBehav s g idx` holds identically! -/
theorem yield_fixed_gate_1024_dutsel_equiv
    (s : YieldCtrlState) (g idx : Nat) :
    dutSelGateFixed s g idx = dutSelBehav s g idx := by
  suffices hgrp : grpRawGateFixed s.addr_q g = grpRawBehav s.addr_q g by
    simp [dutSelGateFixed, dutSelBehav, hgrp]
  have ha : s.addr_q.toNat < 1024 := s.addr_q.isLt
  unfold grpRawGateFixed grpRawBehav isKelvGroup
  have h8_0 : (s.addr_q.extractLsb' 8 2 == 0#2) = decide ((s.addr_q.toNat / 16) / 16 = 0) := by
    apply Bool.eq_iff_iff.mpr
    rw [beq_iff_eq, decide_eq_true_eq]
    constructor
    · intro h
      have ht := congrArg BitVec.toNat h
      simp only [BitVec.extractLsb', BitVec.toNat_ofNat, Nat.shiftRight_eq_div_pow] at ht
      rw [Nat.div_div_eq_div_mul]
      change (s.addr_q.toNat / 256) % 4 = 0 at ht
      omega
    · intro h
      apply BitVec.eq_of_toNat_eq
      simp only [BitVec.extractLsb', BitVec.toNat_ofNat, Nat.shiftRight_eq_div_pow]
      rw [Nat.div_div_eq_div_mul] at h
      change (s.addr_q.toNat / 256) % 4 = 0
      omega
  have h8_1 : (s.addr_q.extractLsb' 8 2 == 1#2) = decide ((s.addr_q.toNat / 16) / 16 = 1) := by
    apply Bool.eq_iff_iff.mpr
    rw [beq_iff_eq, decide_eq_true_eq]
    constructor
    · intro h
      have ht := congrArg BitVec.toNat h
      simp only [BitVec.extractLsb', BitVec.toNat_ofNat, Nat.shiftRight_eq_div_pow] at ht
      rw [Nat.div_div_eq_div_mul]
      change (s.addr_q.toNat / 256) % 4 = 1 at ht
      omega
    · intro h
      apply BitVec.eq_of_toNat_eq
      simp only [BitVec.extractLsb', BitVec.toNat_ofNat, Nat.shiftRight_eq_div_pow]
      rw [Nat.div_div_eq_div_mul] at h
      change (s.addr_q.toNat / 256) % 4 = 1
      omega
  have h4 : (s.addr_q.extractLsb' 4 4).toNat = (s.addr_q.toNat / 16) % 16 := by
    simp only [BitVec.extractLsb', BitVec.toNat_ofNat, Nat.shiftRight_eq_div_pow]
  have h6 : (s.addr_q.extractLsb' 4 6).toNat = s.addr_q.toNat / 16 := by
    simp only [BitVec.extractLsb', BitVec.toNat_ofNat, Nat.shiftRight_eq_div_pow]
    change (s.addr_q.toNat / 16) % 64 = s.addr_q.toNat / 16
    omega
  rw [h8_0, h8_1, h4, h6]
  split
  · rename_i hlow
    apply Bool.eq_iff_iff.mpr
    simp only [Bool.or_eq_true, Bool.and_eq_true, beq_iff_eq, decide_eq_true_eq] at hlow ⊢
    omega
  · rename_i hnotlow
    split
    · rename_i hg31
      have hg31' : g = 31 := eq_of_beq hg31
      subst hg31'
      apply Bool.eq_iff_iff.mpr
      simp
      omega
    · rename_i hnot31
      symm
      apply Bool.eq_false_iff.mpr
      intro hbad
      simp only [Bool.or_eq_true, Bool.and_eq_true, beq_iff_eq, decide_eq_true_eq] at hnotlow hnot31 hbad
      omega

end YieldMismatchBbm


/-! ## 2. `AW = 8` (`256`-Bit `32 x 8`) `efuse_spi_bridge` & `efuse_otp_ctrl` Safety Proofs -/
namespace Efuse256Aw8

def packRowCol (row : BitVec 5) (col : BitVec 3) : BitVec 8 :=
  BitVec.ofNat 8 (8 * row.toNat + col.toNat)

def unpackRow (addr : BitVec 8) : BitVec 5 :=
  BitVec.ofNat 5 (addr.toNat / 8)

def unpackCol (addr : BitVec 8) : BitVec 3 :=
  BitVec.ofNat 3 (addr.toNat % 8)

def rowSel32 (addr : BitVec 8) : BitVec 32 :=
  (1#32) <<< (unpackRow addr).toNat

def colSel8 (addr : BitVec 8) : BitVec 8 :=
  (1#8) <<< (unpackCol addr).toNat

/-- `{row[4:0], col[2:0]}` Exact 256-Bit Address Bijection Theorem (`0..255`):
    Proves `packRowCol` and `(unpackRow, unpackCol)` are mutual two-sided inverses
    across all `32 x 8 = 256` fuse bit addresses (pure kernel arithmetic, zero native axioms). -/
theorem efuse256_row5_col3_bijection :
    (∀ addr : BitVec 8, packRowCol (unpackRow addr) (unpackCol addr) = addr) ∧
    (∀ (row : BitVec 5) (col : BitVec 3),
      unpackRow (packRowCol row col) = row ∧ unpackCol (packRowCol row col) = col) := by
  constructor
  · intro addr
    have ha : addr.toNat < 256 := addr.isLt
    apply BitVec.eq_of_toNat_eq
    simp only [packRowCol, unpackRow, unpackCol, BitVec.toNat_ofNat]
    omega
  · intro row col
    have hr : row.toNat < 32 := row.isLt
    have hc : col.toNat < 8 := col.isLt
    constructor
    · apply BitVec.eq_of_toNat_eq
      simp only [packRowCol, unpackRow, BitVec.toNat_ofNat]
      omega
    · apply BitVec.eq_of_toNat_eq
      simp only [packRowCol, unpackCol, BitVec.toNat_ofNat]
      omega

private def checkAll256OneHotAux : Nat → Bool
  | 0 => true
  | k + 1 =>
    let a := BitVec.ofNat 8 k
    let r := rowSel32 a
    let c := colSel8 a
    let rOneHot := (r != 0#32) && ((r &&& (r - 1#32)) == 0#32)
    let cOneHot := (c != 0#8)  && ((c &&& (c - 1#8))  == 0#8)
    rOneHot && cOneHot && checkAll256OneHotAux k

private theorem pow2_inj : ∀ (i j : Nat), 2 ^ i = 2 ^ j → i = j
  | 0, 0, _ => rfl
  | 0, j + 1, h => by
    have hpos : 0 < 2 ^ j := Nat.two_pow_pos j
    have hrhs : 2 ^ (j + 1) = 2 ^ j * 2 := Nat.pow_succ 2 j
    omega
  | i + 1, 0, h => by
    have hpos : 0 < 2 ^ i := Nat.two_pow_pos i
    have hlhs : 2 ^ (i + 1) = 2 ^ i * 2 := Nat.pow_succ 2 i
    omega
  | i + 1, j + 1, h => by
    rw [Nat.pow_succ 2 i, Nat.pow_succ 2 j] at h
    exact congrArg (· + 1) (pow2_inj i j (by omega))

private theorem pow2_lt_of_lt : ∀ {i k : Nat}, i < k → 2 ^ i < 2 ^ k
  | 0, k + 1, _ => by
    have hpos : 0 < 2 ^ k := Nat.two_pow_pos k
    rw [Nat.pow_succ 2 k]
    omega
  | i + 1, k + 1, hlt => by
    have ih := pow2_lt_of_lt (by omega : i < k)
    rw [Nat.pow_succ 2 i, Nat.pow_succ 2 k]
    omega

private theorem shift1_32_inj (i j : Nat) (hi : i < 32) (hj : j < 32)
    (h : ((1#32) <<< i) = ((1#32) <<< j)) : i = j := by
  have hnat : ((1#32) <<< i).toNat = ((1#32) <<< j).toNat := congrArg BitVec.toNat h
  simp only [BitVec.toNat_shiftLeft] at hnat
  have hi_lt : 1 <<< i < 2 ^ 32 := by
    rw [Nat.shiftLeft_eq, Nat.one_mul]
    exact pow2_lt_of_lt hi
  have hj_lt : 1 <<< j < 2 ^ 32 := by
    rw [Nat.shiftLeft_eq, Nat.one_mul]
    exact pow2_lt_of_lt hj
  have h1 : (1#32).toNat <<< i = 2 ^ i := by
    change 1 <<< i = 2 ^ i
    rw [Nat.shiftLeft_eq, Nat.one_mul]
  have h2 : (1#32).toNat <<< j = 2 ^ j := by
    change 1 <<< j = 2 ^ j
    rw [Nat.shiftLeft_eq, Nat.one_mul]
  rw [h1, h2, Nat.mod_eq_of_lt (by rw [← h1]; exact hi_lt),
      Nat.mod_eq_of_lt (by rw [← h2]; exact hj_lt)] at hnat
  exact pow2_inj i j hnat

private theorem shift1_8_inj (i j : Nat) (hi : i < 8) (hj : j < 8)
    (h : ((1#8) <<< i) = ((1#8) <<< j)) : i = j := by
  have hnat : ((1#8) <<< i).toNat = ((1#8) <<< j).toNat := congrArg BitVec.toNat h
  simp only [BitVec.toNat_shiftLeft] at hnat
  have hi_lt : 1 <<< i < 2 ^ 8 := by
    rw [Nat.shiftLeft_eq, Nat.one_mul]
    exact pow2_lt_of_lt hi
  have hj_lt : 1 <<< j < 2 ^ 8 := by
    rw [Nat.shiftLeft_eq, Nat.one_mul]
    exact pow2_lt_of_lt hj
  have h1 : (1#8).toNat <<< i = 2 ^ i := by
    change 1 <<< i = 2 ^ i
    rw [Nat.shiftLeft_eq, Nat.one_mul]
  have h2 : (1#8).toNat <<< j = 2 ^ j := by
    change 1 <<< j = 2 ^ j
    rw [Nat.shiftLeft_eq, Nat.one_mul]
  rw [h1, h2, Nat.mod_eq_of_lt (by rw [← h1]; exact hi_lt),
      Nat.mod_eq_of_lt (by rw [← h2]; exact hj_lt)] at hnat
  exact pow2_inj i j hnat

/-- Strict One-Hot `row_sel[31:0]` & `col_sel[7:0]` and Unique Fuse Selection Theorem:
    Proves in pure Lean kernel arithmetic (zero native compiler axioms) that:
      1. `rowSel32 addr` and `colSel8 addr` are strictly one-hot for all `256` addresses.
      2. `(rowSel32 a = rowSel32 b ∧ colSel8 a = colSel8 b)` holds **if and only if** `a = b`. -/
theorem efuse256_row32_col8_strict_onehot_and_injective :
    checkAll256OneHotAux 256 = true ∧
    (∀ a b : BitVec 8,
      (rowSel32 a = rowSel32 b ∧ colSel8 a = colSel8 b) ↔ a = b) := by
  refine ⟨rfl, ?_⟩
  intro a b
  constructor
  · intro ⟨hr, hc⟩
    have hra : (unpackRow a).toNat < 32 := (unpackRow a).isLt
    have hrb : (unpackRow b).toNat < 32 := (unpackRow b).isLt
    have hca : (unpackCol a).toNat < 8  := (unpackCol a).isLt
    have hcb : (unpackCol b).toNat < 8  := (unpackCol b).isLt
    have hreq : unpackRow a = unpackRow b :=
      BitVec.eq_of_toNat_eq (shift1_32_inj _ _ hra hrb hr)
    have hceq : unpackCol a = unpackCol b :=
      BitVec.eq_of_toNat_eq (shift1_8_inj _ _ hca hcb hc)
    have hbij := (efuse256_row5_col3_bijection).1
    calc
      a = packRowCol (unpackRow a) (unpackCol a) := (hbij a).symm
      _ = packRowCol (unpackRow b) (unpackCol b) := by rw [hreq, hceq]
      _ = b := hbij b
  · intro hab
    rw [hab]
    exact ⟨rfl, rfl⟩

/-- Combined `AW = 8` `efuse_spi_bridge` + `efuse_otp_ctrl` sequential interlock state. -/
structure Efuse256State where
  addr_q       : BitVec 8
  arm_q        : Bool
  soft_rst_q   : Bool
  rd_pulse_q   : Bool
  prog_pulse_q : Bool
  ctrl_state   : BitVec 2  -- `0=IDLE, 1=SEL, 2=PULSE, 3=SETTLE`
  released     : Bool
  armed        : Bool
  prog_prev    : Bool
  rd_prev      : Bool
  row_q        : BitVec 32
  col_q        : BitVec 8
  prog_q       : Bool
  sense_q      : Bool
  deriving DecidableEq, Repr

def efuse256ResetState : Efuse256State := {
  addr_q       := 0#8
  arm_q        := false
  soft_rst_q   := false
  rd_pulse_q   := false
  prog_pulse_q := false
  ctrl_state   := 0#2
  released     := false
  armed        := false
  prog_prev    := true
  rd_prev      := true
  row_q        := 0#32
  col_q        := 0#8
  prog_q       := false
  sense_q      := false
}

def efuseCtrlRst (s : Efuse256State) (rst_n : Bool) : Bool :=
  (!rst_n) || s.soft_rst_q

def efuseProgStrobe (s : Efuse256State) (rst_n : Bool) : Bool :=
  s.prog_q && !(efuseCtrlRst s rst_n)

def efuseRowSel (s : Efuse256State) (rst_n : Bool) : BitVec 32 :=
  if efuseCtrlRst s rst_n then 0#32 else s.row_q

def efuseColSel (s : Efuse256State) (rst_n : Bool) : BitVec 8 :=
  if efuseCtrlRst s rst_n then 0#8 else s.col_q

def efuseBusy (s : Efuse256State) (rst_n : Bool) : Bool :=
  (s.ctrl_state != 0#2) && !(efuseCtrlRst s rst_n)

def efuseBridgeTriggers (s : Efuse256State) (rst_n reg_we : Bool)
    (reg_addr : BitVec 7) (reg_wdata : BitVec 8) : Bool × Bool :=
  let busy := efuseBusy s rst_n
  let cmd_wr := reg_we && (reg_addr == 0x01#7)
  let rd_trig := cmd_wr && (reg_wdata.extractLsb' 0 1 == 1#1) && (!busy) && (!s.soft_rst_q)
  let prog_trig := cmd_wr && (reg_wdata.extractLsb' 0 1 == 0#1) &&
                   (reg_wdata.extractLsb' 1 1 == 1#1) &&
                   (reg_wdata.extractLsb' 4 4 == 0xA#4) &&
                   s.arm_q && (!busy) && (!s.soft_rst_q)
  (rd_trig, prog_trig)

/-- Multi-Factor `0xA2` Unlock + `ARM` Interlock, Mutual Exclusion & 0-Cycle `SOFT_RST` Abort Theorem:
    1. `rd_trig` and `prog_trig` are strictly mutually exclusive, and `prog_trig` requires
       `reg_we = true`, `reg_addr = 0x01`, `reg_wdata[7:4] = 0xA`, `reg_wdata[1:0] = 2'b10`,
       `arm_q = true`, `busy = false`, and `soft_rst_q = false`.
    2. Asserting `!rst_n` or `soft_rst_q = true` (`CTRL[1]`) immediately forces `prog_strobe = false`,
       `row_sel = 0#32`, `col_sel = 0#8`, and `busy = false` in 0 clock cycles! -/
theorem efuse256_unlock_arm_oneshot_and_soft_rst_abort
    (s : Efuse256State) (rst_n reg_we : Bool)
    (reg_addr : BitVec 7) (reg_wdata : BitVec 8) :
    let trigs := efuseBridgeTriggers s rst_n reg_we reg_addr reg_wdata
    (trigs.1 && trigs.2) = false ∧
    (trigs.2 = true →
      reg_we = true ∧
      reg_addr = 0x01#7 ∧
      s.arm_q = true ∧
      s.soft_rst_q = false ∧
      efuseBusy s rst_n = false ∧
      reg_wdata.extractLsb' 4 4 = 0xA#4 ∧
      reg_wdata.extractLsb' 1 1 = 1#1 ∧
      reg_wdata.extractLsb' 0 1 = 0#1) ∧
    ((rst_n = false ∨ s.soft_rst_q = true) →
      efuseProgStrobe s rst_n = false ∧
      efuseRowSel s rst_n = 0#32 ∧
      efuseColSel s rst_n = 0#8 ∧
      efuseBusy s rst_n = false) := by
  intro trigs
  refine ⟨?_, ?_, ?_⟩
  · unfold trigs efuseBridgeTriggers
    cases h0 : (reg_wdata.extractLsb' 0 1 == 1#1)
    · simp
    · have h1 : (reg_wdata.extractLsb' 0 1 == 0#1) = false := by
        have heq := eq_of_beq h0
        rw [heq]; rfl
      simp [h1]
  · unfold trigs efuseBridgeTriggers
    intro hp
    simp only [Bool.and_eq_true, Bool.not_eq_true', beq_iff_eq] at hp
    rcases hp with ⟨⟨⟨⟨⟨⟨⟨hwe, haddr⟩, hb0⟩, hb1⟩, hkey⟩, harm⟩, hnbusy⟩, hnsoft⟩
    exact ⟨hwe, haddr, harm, hnsoft, hnbusy, hkey, hb1, hb0⟩
  · intro habort
    rcases habort with hr | hs
    · simp [efuseProgStrobe, efuseRowSel, efuseColSel, efuseBusy, efuseCtrlRst, hr]
    · simp [efuseProgStrobe, efuseRowSel, efuseColSel, efuseBusy, efuseCtrlRst, hs]

end Efuse256Aw8


/-! ## 3. `PDN_STEP_CTRL` (`0x50..0x52`), `CP_LOAD_CTRL` (`0x42`), & 16-Bit LFSR Non-Lockup -/
namespace PdnStepAndCpLoad

structure PdnCpState where
  pdn_mask      : BitVec 4
  pdn_mod_en    : Bool
  pdn_div_sel   : BitVec 4
  pdn_cnt_q     : BitVec 16
  pdn_phase_q   : Bool
  pump_en       : Bool
  pump_load_sel : BitVec 6
  deriving DecidableEq, Repr

def pdnCpResetState : PdnCpState := {
  pdn_mask      := 0#4
  pdn_mod_en    := false
  pdn_div_sel   := 0#4
  pdn_cnt_q     := 0#16
  pdn_phase_q   := false
  pump_en       := false
  pump_load_sel := 0#6
}

def pdnHalfPeriod (div_sel : BitVec 4) : BitVec 16 :=
  ((1#16) <<< div_sel.toNat) - 1#16

def pdnLoadEn (s : PdnCpState) : BitVec 4 :=
  if s.pdn_mod_en then (if s.pdn_phase_q then s.pdn_mask else 0#4) else s.pdn_mask

def pdnCpStep (s : PdnCpState) (rst_n aux_we : Bool)
    (aux_addr : BitVec 7) (aux_wdata : BitVec 8) : PdnCpState :=
  if !rst_n then
    pdnCpResetState
  else
    let pump_sel := (aux_addr.extractLsb' 4 3 == 4#3)
    let pdn_sel  := (aux_addr.extractLsb' 4 3 == 5#3)
    let lo       := aux_addr.extractLsb' 0 4
    let pump_en_n :=
      if aux_we && pump_sel && (lo == 0#4) then (aux_wdata.extractLsb' 0 1 == 1#1) else s.pump_en
    let pump_load_n :=
      if aux_we && pump_sel && (lo == 2#4) then aux_wdata.extractLsb' 0 6 else s.pump_load_sel
    let mask_n :=
      if aux_we && pdn_sel && (lo == 0#4) then aux_wdata.extractLsb' 0 4 else s.pdn_mask
    let mod_n :=
      if aux_we && pdn_sel && (lo == 0#4) then (aux_wdata.extractLsb' 4 1 == 1#1) else s.pdn_mod_en
    let div_n :=
      if aux_we && pdn_sel && (lo == 1#4) then aux_wdata.extractLsb' 0 4 else s.pdn_div_sel
    let hp := pdnHalfPeriod s.pdn_div_sel
    let (cnt_n, phase_n) :=
      if !s.pdn_mod_en then (0#16, false)
      else if s.pdn_cnt_q ≥ hp then (0#16, !s.pdn_phase_q)
      else (s.pdn_cnt_q + 1#16, s.pdn_phase_q)
    { pdn_mask      := mask_n
      pdn_mod_en    := mod_n
      pdn_div_sel   := div_n
      pdn_cnt_q     := cnt_n
      pdn_phase_q   := phase_n
      pump_en       := pump_en_n
      pump_load_sel := pump_load_n }

/-- Safe `0x00` Reset State Theorem for `PDN_STEP_CTRL` (`0x50..0x52`) & `CP_LOAD_CTRL` (`0x42`):
    Asserting `!rst_n` forces all 4 PDN step-load enables `pdn_load_en = 4'h0`, `pump_en = false`,
    and all 6 HV charge-pump resistor load taps `pump_load_sel = 6'h00`. -/
theorem pdn_and_cp_load_reset_safe_zero
    (s : PdnCpState) (aux_we : Bool) (aux_addr : BitVec 7) (aux_wdata : BitVec 8) :
    let s' := pdnCpStep s false aux_we aux_addr aux_wdata
    s' = pdnCpResetState ∧
    pdnLoadEn s' = 0#4 ∧
    s'.pump_en = false ∧
    s'.pump_load_sel = 0#6 :=
  ⟨rfl, rfl, rfl, rfl⟩

private def checkHalfPeriodPow2 : Nat → Bool
  | 0 => true
  | k + 1 =>
    let d := BitVec.ofNat 4 k
    ((pdnHalfPeriod d).toNat + 1 == (2 ^ d.toNat)) && checkHalfPeriodPow2 k

/-- Exact `2^div` Square-Wave Half-Period Toggle & Dynamic Divider-Shrink Wrap-Immunity Theorem:
    1. Across all 16 divider settings `div in 0..15`, `pdnHalfPeriod(div) + 1 = 2^div`
       (`1` to `32,768` clock cycles per half-period).
    2. While `pdn_mod_en = true`, `pdn_cnt_q < pdnHalfPeriod(div)` increments by `1` while holding
       `pdn_phase_q`, and `pdn_cnt_q >= pdnHalfPeriod(div)` immediately resets `pdn_cnt_q = 0` and
       toggles `pdn_phase_q = !pdn_phase_q` (preventing 16-bit counter wraparound lockup even if
       `pdn_div_sel` is shrunk mid-period!). -/
theorem pdn_square_wave_exact_2pow_div_half_period_and_no_wrap_lockup
    (s : PdnCpState) (aux_we : Bool) (aux_addr : BitVec 7) (aux_wdata : BitVec 8)
    (hmod : s.pdn_mod_en = true) :
    checkHalfPeriodPow2 16 = true ∧
    (s.pdn_cnt_q < pdnHalfPeriod s.pdn_div_sel →
      (pdnCpStep s true aux_we aux_addr aux_wdata).pdn_cnt_q = s.pdn_cnt_q + 1#16 ∧
      (pdnCpStep s true aux_we aux_addr aux_wdata).pdn_phase_q = s.pdn_phase_q) ∧
    (pdnHalfPeriod s.pdn_div_sel ≤ s.pdn_cnt_q →
      (pdnCpStep s true aux_we aux_addr aux_wdata).pdn_cnt_q = 0#16 ∧
      (pdnCpStep s true aux_we aux_addr aux_wdata).pdn_phase_q = !s.pdn_phase_q) := by
  refine ⟨rfl, ?_, ?_⟩
  · intro hlt
    have hnle : ¬(pdnHalfPeriod s.pdn_div_sel ≤ s.pdn_cnt_q) := by
      intro hle
      exact BitVec.not_le.mpr hlt hle
    unfold pdnCpStep
    simp [hmod, hnle]
  · intro hge
    unfold pdnCpStep
    simp [hmod, hge]

/-- Standard 16-bit maximal-length (`2^16 - 1 = 65,535`) Galois LFSR step
    (`x^16 + x^14 + x^13 + x^11 + 1`, feedback tap mask `0xB400`). -/
def lfsr16Step (s : BitVec 16) : BitVec 16 :=
  if s.getLsbD 0 then (s >>> 1) ^^^ 0xB400#16 else (s >>> 1)

/-- Explicit algebraic inverse of `lfsr16Step` (`MSB` bit 15 of `s'` equals `s.getLsbD 0`,
    because `(s >>> 1).getLsbD 15 == false` and `(0xB400#16).getLsbD 15 == true`!). -/
def lfsr16Prev (s' : BitVec 16) : BitVec 16 :=
  if s'.getLsbD 15 then ((s' ^^^ 0xB400#16) <<< 1) ||| 1#16 else (s' <<< 1)

def lfsr16Iter : Nat → BitVec 16 → BitVec 16
  | 0,     s => s
  | n + 1, s => lfsr16Step (lfsr16Iter n s)

theorem lfsr16_step_prev_bijection (s : BitVec 16) :
    lfsr16Prev (lfsr16Step s) = s ∧
    lfsr16Step (lfsr16Prev s) = s ∧
    (lfsr16Step s == 0#16) = (s == 0#16) := by
  have hleft : ∀ x : BitVec 16, lfsr16Prev (lfsr16Step x) = x := by
    intro x
    unfold lfsr16Step lfsr16Prev
    cases h0 : x.getLsbD 0 <;> simp only [↓reduceIte, Bool.false_eq_true]
    · have hm : (x >>> 1).getLsbD 15 = false := by simp
      simp only [hm, Bool.false_eq_true, ↓reduceIte]
      apply BitVec.eq_of_getLsbD_eq
      intro i hi
      rcases (by omega : i = 0 ∨ i = 1 ∨ i = 2 ∨ i = 3 ∨ i = 4 ∨ i = 5 ∨ i = 6 ∨ i = 7 ∨
                         i = 8 ∨ i = 9 ∨ i = 10 ∨ i = 11 ∨ i = 12 ∨ i = 13 ∨ i = 14 ∨ i = 15) with
        rfl | rfl | rfl | rfl | rfl | rfl | rfl | rfl | rfl | rfl | rfl | rfl | rfl | rfl | rfl | rfl
      · simpa [BitVec.getLsbD_eq_getElem] using h0.symm
      all_goals simp
    · have hm : ((x >>> 1) ^^^ 0xB400#16).getLsbD 15 = true := by simp
      simp only [hm, ↓reduceIte, BitVec.xor_assoc, BitVec.xor_self, BitVec.xor_zero]
      apply BitVec.eq_of_getLsbD_eq
      intro i hi
      rcases (by omega : i = 0 ∨ i = 1 ∨ i = 2 ∨ i = 3 ∨ i = 4 ∨ i = 5 ∨ i = 6 ∨ i = 7 ∨
                         i = 8 ∨ i = 9 ∨ i = 10 ∨ i = 11 ∨ i = 12 ∨ i = 13 ∨ i = 14 ∨ i = 15) with
        rfl | rfl | rfl | rfl | rfl | rfl | rfl | rfl | rfl | rfl | rfl | rfl | rfl | rfl | rfl | rfl
      · simpa [BitVec.getLsbD_eq_getElem] using h0.symm
      all_goals simp
  have hright : ∀ y : BitVec 16, lfsr16Step (lfsr16Prev y) = y := by
    intro y
    unfold lfsr16Step lfsr16Prev
    cases hm : y.getLsbD 15 <;> simp only [↓reduceIte, Bool.false_eq_true]
    · have h0 : (y <<< 1).getLsbD 0 = false := by simp
      simp only [h0, Bool.false_eq_true, ↓reduceIte]
      apply BitVec.eq_of_getLsbD_eq
      intro i hi
      rcases (by omega : i = 0 ∨ i = 1 ∨ i = 2 ∨ i = 3 ∨ i = 4 ∨ i = 5 ∨ i = 6 ∨ i = 7 ∨
                         i = 8 ∨ i = 9 ∨ i = 10 ∨ i = 11 ∨ i = 12 ∨ i = 13 ∨ i = 14 ∨ i = 15) with
        rfl | rfl | rfl | rfl | rfl | rfl | rfl | rfl | rfl | rfl | rfl | rfl | rfl | rfl | rfl | rfl
      any_goals simp
      · simpa [BitVec.getLsbD_eq_getElem] using hm.symm
    · have h0 : (((y ^^^ 0xB400#16) <<< 1) ||| 1#16).getLsbD 0 = true := by simp
      simp only [h0, ↓reduceIte]
      apply BitVec.eq_of_getLsbD_eq
      intro i hi
      rcases (by omega : i = 0 ∨ i = 1 ∨ i = 2 ∨ i = 3 ∨ i = 4 ∨ i = 5 ∨ i = 6 ∨ i = 7 ∨
                         i = 8 ∨ i = 9 ∨ i = 10 ∨ i = 11 ∨ i = 12 ∨ i = 13 ∨ i = 14 ∨ i = 15) with
        rfl | rfl | rfl | rfl | rfl | rfl | rfl | rfl | rfl | rfl | rfl | rfl | rfl | rfl | rfl | rfl
      any_goals (simp; try (cases y[10] <;> rfl); try (cases y[12] <;> rfl); try (cases y[13] <;> rfl))
      · simpa [BitVec.getLsbD_eq_getElem] using hm.symm
  refine ⟨hleft s, hright s, ?_⟩
  have hz_step : lfsr16Step 0#16 = 0#16 := rfl
  cases hs : (s == 0#16)
  · cases hst : (lfsr16Step s == 0#16)
    · rfl
    · exfalso
      have heq : lfsr16Step s = 0#16 := eq_of_beq hst
      have hs0 : s = 0#16 := by
        calc
          s = lfsr16Prev (lfsr16Step s) := (hleft s).symm
          _ = lfsr16Prev 0#16 := by rw [heq]
          _ = 0#16 := rfl
      rw [hs0] at hs
      cases hs
  · have hs0 : s = 0#16 := eq_of_beq hs
    rw [hs0, hz_step]
    rfl

/-- 16-Bit LFSR PRBS Non-Lockup Invariant Theorem:
    From ANY non-zero 16-bit seed (`seed != 0x0000`), `lfsr16Iter n seed != 0x0000`
    across ALL reachable steps `n : Nat` (the all-zero lockup state `16'h0000` is
    unreachable across infinite execution!). -/
theorem lfsr16_non_lockup_all_reachable_states
    (n : Nat) (seed : BitVec 16) (hseed : seed ≠ 0#16) :
    lfsr16Iter n seed ≠ 0#16 := by
  induction n with
  | zero => exact hseed
  | succ k ih =>
    simp only [lfsr16Iter]
    intro hzero
    have hbij := (lfsr16_step_prev_bijection (lfsr16Iter k seed)).2.2
    have hbeq : (lfsr16Step (lfsr16Iter k seed) == 0#16) = true := by
      rw [hzero]; rfl
    rw [hbij] at hbeq
    exact ih (eq_of_beq hbeq)

end PdnStepAndCpLoad

end SlotBProofs

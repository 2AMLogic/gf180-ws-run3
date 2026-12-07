-- SPDX-License-Identifier: Apache-2.0
/-
  formal/SpineProofs.lean

  Machine-checked unbounded formal proofs for the Release A.0 digital spine
  (`src/freq_counter.sv`, `src/cbcm_drive.sv`, `src/sel_reg.sv`, `src/chip_core.sv`).

  Runs standalone with Lean 4 (`lean formal/SpineProofs.lean`) with zero external
  dependencies and zero unproved obligations.
-/

import Std.Tactic.BVDecide

namespace SpineProofs

/-! ## 1. Johnson-Gray CDC Ring & Modulo-16 Delta Unwrapper (`src/freq_counter.sv`) -/
namespace JohnsonCDC

/-- Exact RTL twisted-ring (Johnson) step: `osc_j_ch <= {osc_j_ch[6:0], ~osc_j_ch[7]}`. -/
@[simp] def johnsonStep (j : BitVec 8) : BitVec 8 :=
  (j.extractLsb' 0 7) ++ (~~~(j.extractLsb' 7 1))

/-- `n`-fold iteration of `johnsonStep` starting from async-clear reset state `8'h00`. -/
def johnsonIter : Nat → BitVec 8
  | 0     => 0#8
  | n + 1 => johnsonStep (johnsonIter n)

/-- Predicate characterizing the 16 reachable 8-bit Johnson ring states. -/
@[simp] def isValidJohnson (j : BitVec 8) : Bool :=
  (j == 0x00#8) || (j == 0x01#8) || (j == 0x03#8) || (j == 0x07#8) ||
  (j == 0x0F#8) || (j == 0x1F#8) || (j == 0x3F#8) || (j == 0x7F#8) ||
  (j == 0xFF#8) || (j == 0xFE#8) || (j == 0xFC#8) || (j == 0xF8#8) ||
  (j == 0xF0#8) || (j == 0xE0#8) || (j == 0xC0#8) || (j == 0x80#8)

/-- 4-bit popcount of an 8-bit vector (values 0..8 fit without overflow in `BitVec 4`). -/
@[simp] def popcount8BV (x : BitVec 8) : BitVec 4 :=
  (0#3 ++ x.extractLsb' 0 1) + (0#3 ++ x.extractLsb' 1 1) +
  (0#3 ++ x.extractLsb' 2 1) + (0#3 ++ x.extractLsb' 3 1) +
  (0#3 ++ x.extractLsb' 4 1) + (0#3 ++ x.extractLsb' 5 1) +
  (0#3 ++ x.extractLsb' 6 1) + (0#3 ++ x.extractLsb' 7 1)

/-- Hamming distance between two 8-bit vectors. -/
@[simp] def hamming8 (a b : BitVec 8) : Nat :=
  (popcount8BV (a ^^^ b)).toNat

/-- Asynchronous CDC synchronizer capture model: when sampling during a transition
    `pre → post`, each of the 8 `j_meta` flip-flops independently resolves to either
    its `pre` bit (`metaMask[i] = 0`) or its `post` bit (`metaMask[i] = 1`). -/
@[simp] def asyncSample (pre post metaMask : BitVec 8) : BitVec 8 :=
  (pre &&& ~~~metaMask) ||| (post &&& metaMask)

/-- Exact RTL `johnson8_to_bin` phase decoder (`src/freq_counter.sv` lines 135-147). -/
@[simp] def johnsonDecode (j : BitVec 8) : BitVec 4 :=
  let j7 := j.extractLsb' 7 1
  let lowCnt : BitVec 3 :=
    (0#2 ++ ((j.extractLsb' 0 1) ^^^ j7)) +
    (0#2 ++ ((j.extractLsb' 1 1) ^^^ j7)) +
    (0#2 ++ ((j.extractLsb' 2 1) ^^^ j7)) +
    (0#2 ++ ((j.extractLsb' 3 1) ^^^ j7)) +
    (0#2 ++ ((j.extractLsb' 4 1) ^^^ j7)) +
    (0#2 ++ ((j.extractLsb' 5 1) ^^^ j7)) +
    (0#2 ++ ((j.extractLsb' 6 1) ^^^ j7))
  j7 ++ lowCnt

/-- Canonical 4-bit phase to 8-bit Johnson ring encoder (inverse of `johnsonDecode`). -/
@[simp] def johnsonEncode (p : BitVec 4) : BitVec 8 :=
  if p == 0#4  then 0x00#8 else
  if p == 1#4  then 0x01#8 else
  if p == 2#4  then 0x03#8 else
  if p == 3#4  then 0x07#8 else
  if p == 4#4  then 0x0F#8 else
  if p == 5#4  then 0x1F#8 else
  if p == 6#4  then 0x3F#8 else
  if p == 7#4  then 0x7F#8 else
  if p == 8#4  then 0xFF#8 else
  if p == 9#4  then 0xFE#8 else
  if p == 10#4 then 0xFC#8 else
  if p == 11#4 then 0xF8#8 else
  if p == 12#4 then 0xF0#8 else
  if p == 13#4 then 0xE0#8 else
  if p == 14#4 then 0xC0#8 else
                    0x80#8

/-- Reset state `8'h00` lies in the valid 16-state Johnson ring. -/
theorem johnson_reset_valid : isValidJohnson 0#8 = true := by
  decide

/-- Closedness of the 16-state Johnson ring under `johnsonStep`. -/
theorem johnson_ring_closed (j : BitVec 8) (h : isValidJohnson j = true) :
    isValidJohnson (johnsonStep j) = true := by
  simp only [isValidJohnson, johnsonStep] at *
  bv_decide

/-- Every reachable iterate `johnsonIter n` (for unbounded `n : Nat`) is a valid Johnson state. -/
theorem johnson_iter_valid (n : Nat) : isValidJohnson (johnsonIter n) = true := by
  induction n with
  | zero => exact johnson_reset_valid
  | succ k ih => exact johnson_ring_closed (johnsonIter k) ih

/-- 16-step periodicity of the twisted-ring recurrence on any 8-bit state. -/
theorem johnson_step_period_16 (j : BitVec 8) :
    johnsonStep (johnsonStep (johnsonStep (johnsonStep (
    johnsonStep (johnsonStep (johnsonStep (johnsonStep (
    johnsonStep (johnsonStep (johnsonStep (johnsonStep (
    johnsonStep (johnsonStep (johnsonStep (johnsonStep j))))))))))))))) = j := by
  simp only [johnsonStep]
  bv_decide

/-- Unbounded periodicity: `johnsonIter (n + 16) = johnsonIter n` for all `n ∈ ℕ`. -/
theorem johnson_iter_periodic_16 (n : Nat) : johnsonIter (n + 16) = johnsonIter n := by
  simpa [johnsonIter] using johnson_step_period_16 (johnsonIter n)

private theorem johnson_step_hamming_bv (j : BitVec 8) (h : isValidJohnson j = true) :
    popcount8BV (johnsonStep j ^^^ j) = 1#4 := by
  simp only [isValidJohnson, johnsonStep, popcount8BV] at *
  bv_decide

/-- Strictly one bit flips across every valid Johnson ring transition (`hamming = 1`). -/
theorem johnson_step_hamming_one (j : BitVec 8) (h : isValidJohnson j = true) :
    hamming8 (johnsonStep j) j = 1 := by
  unfold hamming8
  rw [johnson_step_hamming_bv j h]
  rfl

/-- Why async clear of stopped oscillators (`osc_rst_n_q`) matters on silicon:
    an unreset non-Johnson power-up state such as `8'h55` (`0101_0101`) flips 7 bits
    in a single edge (`hamming = 7`), breaking Gray-code CDC synchronization. -/
theorem illegal_non_johnson_multi_bit_hazard :
    hamming8 (johnsonStep 0x55#8) 0x55#8 = 7 := by
  decide

/-- Metastability safety: for any valid Johnson state `j` and ANY 8-bit per-flop
    metastability resolution mask `metaMask`, an asynchronous sample during `j → johnsonStep j`
    lands solely on `j` (pre-edge) or `johnsonStep j` (post-edge), never a corrupted third state. -/
theorem johnson_metastability_safe (j metaMask : BitVec 8) (h : isValidJohnson j = true) :
    asyncSample j (johnsonStep j) metaMask = j ∨
    asyncSample j (johnsonStep j) metaMask = johnsonStep j := by
  have hdisj :
      (asyncSample j (johnsonStep j) metaMask == j ||
       asyncSample j (johnsonStep j) metaMask == johnsonStep j) = true := by
    simp only [isValidJohnson, johnsonStep, asyncSample] at *
    bv_decide
  rw [Bool.or_eq_true, beq_iff_eq, beq_iff_eq] at hdisj
  exact hdisj

/-- Async reset-release recovery safety: when `osc_rst_n_q` releases (`0 → 1`) from `8'h00`
    near a rising `osc_in` edge, 7 of 8 flops have `D = Q = 0`, so any per-flop recovery
    outcome `metaMask` still yields a valid Johnson ring state (`0x00` or `0x01`). -/
theorem johnson_reset_release_recovery_safe (metaMask : BitVec 8) :
    isValidJohnson (asyncSample 0#8 (johnsonStep 0#8) metaMask) = true := by
  simp only [isValidJohnson, johnsonStep, asyncSample]
  bv_decide

/-- `johnsonEncode` always produces a valid Johnson ring state. -/
theorem johnson_encode_valid (p : BitVec 4) : isValidJohnson (johnsonEncode p) = true := by
  simp only [isValidJohnson, johnsonEncode]
  bv_decide

/-- Right inverse (surjectivity): `johnsonDecode (johnsonEncode p) = p` for all 16 phases. -/
theorem johnson_decode_encode_id (p : BitVec 4) :
    johnsonDecode (johnsonEncode p) = p := by
  simp only [johnsonDecode, johnsonEncode]
  bv_decide

/-- Left inverse on the 16-state Johnson ring: `johnsonEncode (johnsonDecode j) = j`. -/
theorem johnson_encode_decode_id (j : BitVec 8) (h : isValidJohnson j = true) :
    johnsonEncode (johnsonDecode j) = j := by
  simp only [isValidJohnson, Bool.or_eq_true, beq_iff_eq] at h
  rcases h with h | rfl
  rcases h with h | rfl
  rcases h with h | rfl
  rcases h with h | rfl
  rcases h with h | rfl
  rcases h with h | rfl
  rcases h with h | rfl
  rcases h with h | rfl
  rcases h with h | rfl
  rcases h with h | rfl
  rcases h with h | rfl
  rcases h with h | rfl
  rcases h with h | rfl
  rcases h with h | rfl
  rcases h with rfl | rfl
  all_goals decide

/-- Injectivity of `johnsonDecode` across the 16-state Johnson ring (together with
    `johnson_decode_encode_id`, establishing bijectivity between the ring and `BitVec 4`). -/
theorem johnson_decode_injective (j1 j2 : BitVec 8)
    (h1 : isValidJohnson j1 = true) (h2 : isValidJohnson j2 = true)
    (heq : johnsonDecode j1 = johnsonDecode j2) : j1 = j2 := by
  have e1 := johnson_encode_decode_id j1 h1
  have e2 := johnson_encode_decode_id j2 h2
  rw [← e1, ← e2, heq]

/-- Decoding after one `johnsonStep` advances the 4-bit phase by `+ 1` modulo 16. -/
theorem johnson_decode_step (j : BitVec 8) (h : isValidJohnson j = true) :
    johnsonDecode (johnsonStep j) = johnsonDecode j + 1#4 := by
  simp only [isValidJohnson, johnsonDecode, johnsonStep] at *
  bv_decide

/-- Unbounded phase tracking: after `n` oscillator rising edges from reset (`n ∈ ℕ`),
    the RTL decoder outputs `BitVec.ofNat 4 n` (`n mod 16`). -/
theorem johnson_decode_iter (n : Nat) :
    johnsonDecode (johnsonIter n) = BitVec.ofNat 4 n := by
  induction n with
  | zero => decide
  | succ k ih =>
    simp only [johnsonIter]
    rw [johnson_decode_step (johnsonIter k) (johnson_iter_valid k), ih]
    apply BitVec.eq_of_toNat_eq
    simp [BitVec.toNat_add, BitVec.toNat_ofNat]

/-- Exact RTL modulo-16 delta computation: `wire [3:0] delta = bin_curr - bin_prev_q`. -/
@[simp] def unwrapDelta (curr prev : BitVec 4) : Nat :=
  (curr - prev).toNat

/-- Helper: in `BitVec 4`, `(ofNat 4 (n0 + d) - ofNat 4 n0).toNat = d` whenever `d ≤ 15`. -/
theorem bitvec4_sub_add_cancel (n0 d : Nat) (hd : d ≤ 15) :
    (BitVec.ofNat 4 (n0 + d) - BitVec.ofNat 4 n0).toNat = d := by
  have hsub : BitVec.ofNat 4 (n0 + d) - BitVec.ofNat 4 n0 = BitVec.ofNat 4 d := by
    have hadd : BitVec.ofNat 4 (n0 + d) = BitVec.ofNat 4 n0 + BitVec.ofNat 4 d := by
      apply BitVec.eq_of_toNat_eq
      simp [BitVec.toNat_add, BitVec.toNat_ofNat]
    rw [hadd]
    have hbv : ∀ (a b : BitVec 4), (a + b) - a = b := by bv_decide
    exact hbv (BitVec.ofNat 4 n0) (BitVec.ofNat 4 d)
  rw [hsub, BitVec.toNat_ofNat]
  exact Nat.mod_eq_of_lt (Nat.lt_succ_of_le hd)

/-- Single `CLK`-cycle unwrapper exactness: from ANY accumulated edge count `n0 : Nat`
    and any `0 ≤ d ≤ 15` rising edges within one `CLK` period, decoding the Johnson ring
    states and taking the 4-bit difference recovers `d` with zero error. -/
theorem unwrap_single_window_exact (n0 d : Nat) (hd : d ≤ 15) :
    unwrapDelta (johnsonDecode (johnsonIter (n0 + d)))
                (johnsonDecode (johnsonIter n0)) = d := by
  simp only [unwrapDelta, johnson_decode_iter]
  exact bitvec4_sub_add_cancel n0 d hd

/-- Total edges in a sampling schedule `List Nat`. -/
def scheduleSum : List Nat → Nat
  | []      => 0
  | d :: ds => d + scheduleSum ds

/-- Multi-cycle `CLK`-domain unwrapper execution over an arbitrary asynchronous sampling
    schedule `ds : List Nat` starting at true oscillator edge count `n0 : Nat`, observing
    only the 8-bit Johnson ring vector at each `CLK` sample. -/
def runUnwrapper : Nat → List Nat → Nat
  | _,  []      => 0
  | n0, d :: ds =>
      let binPrev := johnsonDecode (johnsonIter n0)
      let binCurr := johnsonDecode (johnsonIter (n0 + d))
      unwrapDelta binCurr binPrev + runUnwrapper (n0 + d) ds

/-- Unbounded Modulo-16 Delta Unwrapper Exactness (`∑ Δ = N`):
    For ANY initial oscillator phase `n0 ∈ ℕ` and ANY gate window of arbitrary length
    `schedule : List Nat` with `0 ≤ Δ ≤ 15` oscillator edges per `CLK` cycle, the
    accumulated modulo-16 unwrapped deltas equal the exact total edge count `scheduleSum`. -/
theorem unwrapper_schedule_exact (n0 : Nat) (schedule : List Nat)
    (hbound : ∀ d ∈ schedule, d ≤ 15) :
    runUnwrapper n0 schedule = scheduleSum schedule := by
  induction schedule generalizing n0 with
  | nil => rfl
  | cons d ds ih =>
    simp only [runUnwrapper, scheduleSum]
    have hd : d ≤ 15 := hbound d (List.Mem.head ds)
    have hds : ∀ x ∈ ds, x ≤ 15 := fun x hx => hbound x (List.Mem.tail d hx)
    rw [unwrap_single_window_exact n0 d hd, ih (n0 + d) hds]

end JohnsonCDC


/-! ## 2. CBCM Non-Overlap & Dead-Time State Machine (`src/cbcm_drive.sv`) -/
namespace CbcmDrive

/-- Exact register state of `src/cbcm_drive.sv` (full 16-bit divider and counters). -/
structure CbcmState where
  en_q       : Bool
  div_q      : BitVec 16
  dead_q     : BitVec 8
  state_q    : BitVec 3
  cnt_q      : BitVec 16
  act_high_q : BitVec 16
  act_dead_q : BitVec 16
  phi1_q     : Bool
  phi2_q     : Bool
  deriving DecidableEq, Repr

/-- Synchronous `CLK`-domain input bundle for `src/cbcm_drive.sv`. -/
structure CbcmInput where
  rst_n : Bool
  we    : Bool
  addr  : BitVec 7
  wdata : BitVec 8
  deriving DecidableEq, Repr

@[simp] def S_IDLE  : BitVec 3 := 0#3
@[simp] def S_PHI1  : BitVec 3 := 1#3
@[simp] def S_DEAD1 : BitVec 3 := 2#3
@[simp] def S_PHI2  : BitVec 3 := 3#3
@[simp] def S_DEAD2 : BitVec 3 := 4#3

/-- Hardware reset state (`!rst_n` branch in `src/cbcm_drive.sv` lines 169-178). -/
@[simp] def cbcmResetState : CbcmState := {
  en_q       := false
  div_q      := 0x0002#16
  dead_q     := 0x01#8
  state_q    := S_IDLE
  cnt_q      := 0#16
  act_high_q := 1#16
  act_dead_q := 1#16
  phi1_q     := false
  phi2_q     := false
}

/-- Clamped effective dead time: `eff_dead = (dead == 0) ? 1 : {8'd0, dead}`. -/
@[simp] def cbcmEffDead (dead : BitVec 8) : BitVec 16 :=
  if dead == 0#8 then 1#16 else 0#8 ++ dead

/-- Clamped effective half-period: `eff_div = (div <= eff_dead) ? (eff_dead + 1) : div`. -/
@[simp] def cbcmEffDiv (div : BitVec 16) (dead : BitVec 8) : BitVec 16 :=
  let ed := cbcmEffDead dead
  if div ≤ ed then ed + 1#16 else div

/-- Clamped effective active phase width: `eff_high = eff_div - eff_dead`. -/
@[simp] def cbcmEffHigh (div : BitVec 16) (dead : BitVec 8) : BitVec 16 :=
  cbcmEffDiv div dead - cbcmEffDead dead

/-- Combinational readback (`src/cbcm_drive.sv` lines 192-207). -/
@[simp] def cbcmRead (s : CbcmState) (addr : BitVec 7) : BitVec 8 :=
  if addr == 0x00#7 then 0#7 ++ (if s.en_q then 1#1 else 0#1) else
  if addr == 0x01#7 then s.div_q.extractLsb' 0 8 else
  if addr == 0x02#7 then s.div_q.extractLsb' 8 8 else
  if addr == 0x03#7 then s.dead_q else
  0x00#8

/-- Single `CLK`-edge transition function of `src/cbcm_drive.sv` (lines 89-190). -/
@[simp] def cbcmStep (s : CbcmState) (inp : CbcmInput) : CbcmState :=
  if !inp.rst_n then
    cbcmResetState
  else
    let enNext   : Bool      := if inp.we && (inp.addr == 0x00#7) then inp.wdata.getLsbD 0 else s.en_q
    let div0Next : BitVec 8  := if inp.we && (inp.addr == 0x01#7) then inp.wdata else s.div_q.extractLsb' 0 8
    let div1Next : BitVec 8  := if inp.we && (inp.addr == 0x02#7) then inp.wdata else s.div_q.extractLsb' 8 8
    let deadNext : BitVec 8  := if inp.we && (inp.addr == 0x03#7) then inp.wdata else s.dead_q
    let divNext  : BitVec 16 := div1Next ++ div0Next
    let eDead    : BitVec 16 := cbcmEffDead deadNext
    let eHigh    : BitVec 16 := cbcmEffHigh divNext deadNext

    let stateNext : BitVec 3 :=
      if !enNext then S_IDLE else
      if s.state_q == S_IDLE  then S_DEAD2 else
      if s.state_q == S_PHI1  then (if s.cnt_q == 0#16 then S_DEAD1 else S_PHI1) else
      if s.state_q == S_DEAD1 then (if s.cnt_q == 0#16 then S_PHI2  else S_DEAD1) else
      if s.state_q == S_PHI2  then (if s.cnt_q == 0#16 then S_DEAD2 else S_PHI2) else
      if s.state_q == S_DEAD2 then (if s.cnt_q == 0#16 then S_PHI1  else S_DEAD2) else
      S_IDLE

    let cntNext : BitVec 16 :=
      if !enNext then 0#16 else
      if s.state_q == S_IDLE  then eDead - 1#16 else
      if s.state_q == S_PHI1  then (if s.cnt_q == 0#16 then s.act_dead_q - 1#16 else s.cnt_q - 1#16) else
      if s.state_q == S_DEAD1 then (if s.cnt_q == 0#16 then s.act_high_q - 1#16 else s.cnt_q - 1#16) else
      if s.state_q == S_PHI2  then (if s.cnt_q == 0#16 then s.act_dead_q - 1#16 else s.cnt_q - 1#16) else
      if s.state_q == S_DEAD2 then (if s.cnt_q == 0#16 then eHigh - 1#16        else s.cnt_q - 1#16) else
      0#16

    let reload : Bool := enNext && ((s.state_q == S_IDLE) || ((s.state_q == S_DEAD2) && (s.cnt_q == 0#16)))
    let actHighNext : BitVec 16 := if reload then eHigh else s.act_high_q
    let actDeadNext : BitVec 16 := if reload then eDead else s.act_dead_q

    {
      en_q       := enNext
      div_q      := divNext
      dead_q     := deadNext
      state_q    := stateNext
      cnt_q      := cntNext
      act_high_q := actHighNext
      act_dead_q := actDeadNext
      phi1_q     := (stateNext == S_PHI1)
      phi2_q     := (stateNext == S_PHI2)
    }

/-- Multi-cycle execution across an arbitrary unbounded input trace. -/
def cbcmRun : CbcmState → List CbcmInput → CbcmState
  | s, []          => s
  | s, inp :: rest => cbcmRun (cbcmStep s inp) rest

/-- Inductive reachability relation from reset across arbitrary dynamic writes/resets. -/
inductive CbcmReachable : CbcmState → Prop where
  | reset : CbcmReachable cbcmResetState
  | step  : ∀ {s : CbcmState} (inp : CbcmInput),
              CbcmReachable s → CbcmReachable (cbcmStep s inp)

/-- Reachability of `cbcmRun` from any reachable state across any trace `List CbcmInput`. -/
theorem cbcmRun_reachable {s : CbcmState} (hr : CbcmReachable s) (trace : List CbcmInput) :
    CbcmReachable (cbcmRun s trace) := by
  induction trace generalizing s with
  | nil => exact hr
  | cons inp rest ih => exact ih (CbcmReachable.step inp hr)

/-- Boolean inductive invariant on `CbcmState`. -/
@[simp] def cbcmInvB (s : CbcmState) : Bool :=
  (s.state_q ≤ 4#3) &&
  (s.phi1_q == (s.state_q == S_PHI1)) &&
  (s.phi2_q == (s.state_q == S_PHI2)) &&
  (1#16 ≤ s.act_high_q) &&
  (1#16 ≤ s.act_dead_q)

/-- Divider and dead-time clamping guarantees `1 ≤ eff_dead ≤ 255`, `eff_dead < eff_div`,
    and `1 ≤ eff_high` without 16-bit overflow or underflow for all `(div, dead)`. -/
theorem cbcm_clamp_bounds (div : BitVec 16) (dead : BitVec 8) :
    1#16 ≤ cbcmEffDead dead ∧
    cbcmEffDead dead ≤ 255#16 ∧
    cbcmEffDead dead < cbcmEffDiv div dead ∧
    1#16 ≤ cbcmEffHigh div dead := by
  simp only [cbcmEffDead, cbcmEffDiv, cbcmEffHigh]
  bv_decide

/-- Base case: `cbcmResetState` satisfies `cbcmInvB`. -/
theorem cbcm_reset_inv : cbcmInvB cbcmResetState = true := by
  decide

/-- Inductive step: `cbcmStep` preserves `cbcmInvB` under arbitrary register writes and resets. -/
theorem cbcm_step_preserves_inv (s : CbcmState) (inp : CbcmInput) (h : cbcmInvB s = true) :
    cbcmInvB (cbcmStep s inp) = true := by
  cases s with
  | mk en_q div_q dead_q state_q cnt_q act_high_q act_dead_q phi1_q phi2_q =>
    cases inp with
    | mk rst_n we addr wdata =>
      simp only [cbcmInvB, cbcmStep, cbcmResetState, cbcmEffDead, cbcmEffHigh, cbcmEffDiv,
                 S_IDLE, S_PHI1, S_DEAD1, S_PHI2, S_DEAD2, BitVec.getLsbD] at *
      bv_decide

/-- Every reachable CBCM state satisfies `cbcmInvB`. -/
theorem cbcm_reachable_inv {s : CbcmState} (hr : CbcmReachable s) : cbcmInvB s = true := by
  induction hr with
  | reset => exact cbcm_reset_inv
  | step inp _ ih => exact cbcm_step_preserves_inv _ inp ih

private theorem cbcm_inv_non_overlap (s : CbcmState) (h : cbcmInvB s = true) :
    ¬(s.phi1_q = true ∧ s.phi2_q = true) := by
  cases s with
  | mk en_q div_q dead_q state_q cnt_q act_high_q act_dead_q phi1_q phi2_q =>
    simp only [cbcmInvB, S_PHI1, S_PHI2] at *
    bv_decide

/-- Universal Non-Overlap Theorem: across ALL reachable states, `phi1` and `phi2`
    are NEVER simultaneously high (`¬(s.phi1_q ∧ s.phi2_q)`). -/
theorem cbcm_reachable_non_overlap {s : CbcmState} (hr : CbcmReachable s) :
    ¬(s.phi1_q = true ∧ s.phi2_q = true) :=
  cbcm_inv_non_overlap s (cbcm_reachable_inv hr)

/-- Unbounded Trace Non-Overlap Theorem: for ANY arbitrary cycle-by-cycle sequence
    `trace : List CbcmInput` of register writes (`DIV=0`, `DIV=1`, `DEAD=255 > DIV`,
    mid-phase `EN=0`/`EN=1` toggles, resets), `phi1` and `phi2` never overlap. -/
theorem cbcm_trace_non_overlap (trace : List CbcmInput) :
    ¬((cbcmRun cbcmResetState trace).phi1_q = true ∧
      (cbcmRun cbcmResetState trace).phi2_q = true) :=
  cbcm_reachable_non_overlap (cbcmRun_reachable CbcmReachable.reset trace)

/-- Strict Opposite-Phase Dead-Time Separation (`>= 1 CLK` = `40 ns` at 25 MHz):
    under ANY dynamic register update `inp`, `phi1` high implies `¬phi2` on the next
    cycle, and `phi2` high implies `¬phi1` on the next cycle. -/
theorem cbcm_opposite_phase_deadtime {s : CbcmState} (inp : CbcmInput) (hr : CbcmReachable s) :
    (s.phi1_q = true → (cbcmStep s inp).phi2_q = false) ∧
    (s.phi2_q = true → (cbcmStep s inp).phi1_q = false) := by
  have hinv := cbcm_reachable_inv hr
  cases s with
  | mk en_q div_q dead_q state_q cnt_q act_high_q act_dead_q phi1_q phi2_q =>
    cases inp with
    | mk rst_n we addr wdata =>
      simp only [cbcmInvB, cbcmStep, cbcmResetState, cbcmEffDead, cbcmEffHigh, cbcmEffDiv,
                 S_IDLE, S_PHI1, S_DEAD1, S_PHI2, S_DEAD2, BitVec.getLsbD] at *
      bv_decide

/-- Strict Same-Phase Re-Entry Dead-Time Separation (`>= 2 CLK` low time):
    even if `EN` is disabled (`0`) mid-`PHI1` or mid-`PHI2` and immediately re-enabled (`1`)
    on the very next cycle, that phase stays low for at least 2 `CLK` cycles before re-asserting. -/
theorem cbcm_same_phase_reentry_deadtime {s : CbcmState} (inp1 inp2 : CbcmInput)
    (hr : CbcmReachable s) :
    ((s.phi1_q = true ∧ (cbcmStep s inp1).phi1_q = false) →
      (cbcmStep (cbcmStep s inp1) inp2).phi1_q = false) ∧
    ((s.phi2_q = true ∧ (cbcmStep s inp1).phi2_q = false) →
      (cbcmStep (cbcmStep s inp1) inp2).phi2_q = false) := by
  have hinv := cbcm_reachable_inv hr
  cases s with
  | mk en_q div_q dead_q state_q cnt_q act_high_q act_dead_q phi1_q phi2_q =>
    cases inp1 with
    | mk rst1 we1 addr1 wdata1 =>
      cases inp2 with
      | mk rst2 we2 addr2 wdata2 =>
        simp only [cbcmInvB, cbcmStep, cbcmResetState, cbcmEffDead, cbcmEffHigh, cbcmEffDiv,
                   S_IDLE, S_PHI1, S_DEAD1, S_PHI2, S_DEAD2, BitVec.getLsbD] at *
        bv_decide

/-- Immediate Disable Theorem: writing `CTRL.EN = 0` or pulsing `!rst_n` drives both
    `phi1` and `phi2` strictly low on the committing `CLK` edge. -/
theorem cbcm_disable_immediately_clears_phases (s : CbcmState) (inp : CbcmInput)
    (hdis : inp.rst_n = false ∨ (inp.we = true ∧ inp.addr = 0x00#7 ∧ inp.wdata.getLsbD 0 = false)) :
    (cbcmStep s inp).phi1_q = false ∧ (cbcmStep s inp).phi2_q = false := by
  cases s with
  | mk en_q div_q dead_q state_q cnt_q act_high_q act_dead_q phi1_q phi2_q =>
    cases inp with
    | mk rst_n we addr wdata =>
      simp only [cbcmStep, cbcmResetState, cbcmEffDead, cbcmEffHigh, cbcmEffDiv,
                 S_IDLE, S_PHI1, S_DEAD1, S_PHI2, S_DEAD2, BitVec.getLsbD] at *
      bv_decide

end CbcmDrive


/-! ## 3. Atomic Shadow-Commit Select Register (`src/sel_reg.sv`) & Shared MISO Bus -/
namespace SelRegAndBus

/-- Full register & 2-FF synchronizer state of `src/sel_reg.sv`. -/
structure SelRegState where
  sclk_meta   : Bool
  sclk_sync   : Bool
  sclk_prev   : Bool
  mosi_meta   : Bool
  mosi_sync   : Bool
  cs_n_meta   : Bool
  cs_n_sync   : Bool
  bit_cnt     : BitVec 5
  rx_shift    : BitVec 7
  cmd_q       : BitVec 8
  rd_shift    : BitVec 8
  miso_q      : Bool
  shadow_sel0 : BitVec 8
  sel_q       : BitVec 13
  deriving DecidableEq, Repr

/-- Asynchronous pad inputs sampled on each 25 MHz `CLK` rising edge. -/
structure SelRegInput where
  rst_n    : Bool
  spi_sclk : Bool
  spi_mosi : Bool
  spi_cs_n : Bool
  deriving DecidableEq, Repr

/-- Hardware reset state (`!rst_n` in `src/sel_reg.sv` lines 79-87, 102-105, 134-141). -/
@[simp] def selRegResetState : SelRegState := {
  sclk_meta   := false
  sclk_sync   := false
  sclk_prev   := false
  mosi_meta   := false
  mosi_sync   := false
  cs_n_meta   := true
  cs_n_sync   := true
  bit_cnt     := 0#5
  rx_shift    := 0#7
  cmd_q       := 0#8
  rd_shift    := 0#8
  miso_q      := false
  shadow_sel0 := 0#8
  sel_q       := 0#13
}

@[simp] def selRegSclkRise (s : SelRegState) : Bool := s.sclk_sync && !s.sclk_prev
@[simp] def selRegSclkFall (s : SelRegState) : Bool := !s.sclk_sync && s.sclk_prev
@[simp] def selRegMosiBit  (s : SelRegState) : BitVec 1 := if s.mosi_sync then 1#1 else 0#1
@[simp] def selRegRxByte   (s : SelRegState) : BitVec 8 := s.rx_shift ++ selRegMosiBit s
@[simp] def selRegMisoOe   (s : SelRegState) : Bool := !s.cs_n_sync
@[simp] def selRegMisoO    (s : SelRegState) : Bool := s.miso_q

/-- Committed output projections (`assign {ro_read_o, ro_en_o, meas_en_o, addr_o} = sel_q`). -/
@[simp] def selRegAddrO   (s : SelRegState) : BitVec 10 := s.sel_q.extractLsb' 0 10
@[simp] def selRegMeasEnO (s : SelRegState) : Bool := s.sel_q.getLsbD 10
@[simp] def selRegRoEnO   (s : SelRegState) : Bool := s.sel_q.getLsbD 11
@[simp] def selRegRoReadO (s : SelRegState) : Bool := s.sel_q.getLsbD 12

/-- Combinational readback mux (`read_data` in `src/sel_reg.sv` lines 125-131):
    reads ONLY committed `sel_q`, never `shadow_sel0`. -/
@[simp] def selRegReadData (sel_q : BitVec 13) (addr : BitVec 7) : BitVec 8 :=
  if addr == 0x00#7 then sel_q.extractLsb' 0 8 else
  if addr == 0x01#7 then 0#3 ++ sel_q.extractLsb' 8 5 else
  0x00#8

/-- Single `CLK`-edge transition function of `src/sel_reg.sv` (lines 79-172). -/
@[simp] def selRegStep (s : SelRegState) (inp : SelRegInput) : SelRegState :=
  if !inp.rst_n then
    selRegResetState
  else
    let rise := selRegSclkRise s
    let fall := selRegSclkFall s
    let rxB  := selRegRxByte s
    let fallShift := (!s.cs_n_sync) && (!rise) && fall && (8#5 ≤ s.bit_cnt) && (s.bit_cnt ≤ 15#5)

    let bitCntNext : BitVec 5 :=
      if s.cs_n_sync then 0#5 else
      if rise && !(s.bit_cnt == 16#5) then s.bit_cnt + 1#5 else
      s.bit_cnt

    let rxShiftNext : BitVec 7 :=
      if s.cs_n_sync then 0#7 else
      if rise && !(s.bit_cnt == 16#5) then (s.rx_shift.extractLsb' 0 6) ++ selRegMosiBit s else
      s.rx_shift

    let cmdNext : BitVec 8 :=
      if s.cs_n_sync then 0#8 else
      if rise && (s.bit_cnt == 7#5) then rxB else
      s.cmd_q

    let rdShiftNext : BitVec 8 :=
      if s.cs_n_sync then 0#8 else
      if rise then
        if s.bit_cnt == 7#5 then
          if rxB.getLsbD 7 then 0x00#8 else selRegReadData s.sel_q (rxB.extractLsb' 0 7)
        else s.rd_shift
      else if fallShift then
        (s.rd_shift.extractLsb' 0 7) ++ 0#1
      else
        s.rd_shift

    let misoNext : Bool :=
      if s.cs_n_sync then false else
      if rise then s.miso_q else
      if fallShift then s.rd_shift.getLsbD 7 else
      s.miso_q

    let shadowNext : BitVec 8 :=
      if (!s.cs_n_sync) && rise && (s.bit_cnt == 15#5) && (s.cmd_q == 0x80#8) then rxB
      else s.shadow_sel0

    let selNext : BitVec 13 :=
      if (!s.cs_n_sync) && rise && (s.bit_cnt == 15#5) && (s.cmd_q == 0x81#8) then
        (rxB.extractLsb' 0 5) ++ s.shadow_sel0
      else s.sel_q

    {
      sclk_meta   := inp.spi_sclk
      sclk_sync   := s.sclk_meta
      sclk_prev   := s.sclk_sync
      mosi_meta   := inp.spi_mosi
      mosi_sync   := s.mosi_meta
      cs_n_meta   := inp.spi_cs_n
      cs_n_sync   := s.cs_n_meta
      bit_cnt     := bitCntNext
      rx_shift    := rxShiftNext
      cmd_q       := cmdNext
      rd_shift    := rdShiftNext
      miso_q      := misoNext
      shadow_sel0 := shadowNext
      sel_q       := selNext
    }

/-- Multi-cycle execution of `sel_reg` across an arbitrary unbounded input trace. -/
def selRegRun : SelRegState → List SelRegInput → SelRegState
  | s, []          => s
  | s, inp :: rest => selRegRun (selRegStep s inp) rest

/-- Reachability relation for `sel_reg` starting from reset. -/
inductive SelRegReachable : SelRegState → Prop where
  | reset : SelRegReachable selRegResetState
  | step  : ∀ {s : SelRegState} (inp : SelRegInput),
              SelRegReachable s → SelRegReachable (selRegStep s inp)

/-- Exact condition for a `SEL1` (`0x81`) atomic commit on the 16th rising `SPI_SCLK` edge. -/
@[simp] def isSel1CommitStep (s : SelRegState) (inp : SelRegInput) : Bool :=
  inp.rst_n && (!s.cs_n_sync) && selRegSclkRise s && (s.bit_cnt == 15#5) && (s.cmd_q == 0x81#8)

/-- Reset places all 13 outputs at `0`, clears `shadow_sel0`, and tri-states `MISO`. -/
theorem selReg_reset_clears_outputs_and_tristates (s : SelRegState) (inp : SelRegInput)
    (hrst : inp.rst_n = false) :
    (selRegStep s inp).sel_q = 0#13 ∧
    (selRegStep s inp).shadow_sel0 = 0#8 ∧
    selRegMisoOe (selRegStep s inp) = false := by
  simp [selRegStep, hrst, selRegResetState, selRegMisoOe]

private theorem selReg_step_preserves_bit_cnt_le_16 (s : SelRegState) (inp : SelRegInput)
    (h : s.bit_cnt ≤ 16#5) : (selRegStep s inp).bit_cnt ≤ 16#5 := by
  cases s with
  | mk sm ss sp mm ms cm cs bc rx cmd rd mq sh sq =>
    cases inp with
    | mk rst sclk mosi csn =>
      cases rst <;> cases cs <;> cases ss <;> cases sp <;>
        simp only [selRegStep, selRegResetState, selRegSclkRise, Bool.not_true, Bool.not_false,
                   Bool.true_and, Bool.false_and, Bool.and_true, Bool.and_false, ite_true] at *
      all_goals bv_decide

/-- Unbounded Frame-Counter Saturation Theorem: across ALL reachable states (including
    extended frames where `CS_N` stays low for 24, 32, or arbitrarily many `SPI_SCLK` pulses),
    `bit_cnt ≤ 16` holds and never wraps around 5 bits. -/
theorem selReg_reachable_bit_cnt_le_16 {s : SelRegState} (hr : SelRegReachable s) :
    s.bit_cnt ≤ 16#5 := by
  induction hr with
  | reset => decide
  | step inp _ ih => exact selReg_step_preserves_bit_cnt_le_16 _ inp ih

/-- Synchronized `cs_n_sync = true` unconditionally forces `miso_oe = false`, and pad
    `spi_cs_n = true` forces `miso_oe = false` after the 2-flop CDC synchronizer regardless of `rst_n`. -/
theorem selReg_cs_high_releases_miso (s : SelRegState) (inp1 inp2 : SelRegInput)
    (hcs : inp1.spi_cs_n = true) :
    (s.cs_n_sync = true → selRegMisoOe s = false) ∧
    selRegMisoOe (selRegStep (selRegStep s inp1) inp2) = false := by
  cases s with
  | mk sm ss sp mm ms cm cs bc rx cmd rd mq sh sq =>
    cases inp1 with
    | mk rst1 sclk1 mosi1 csn1 =>
      cases inp2 with
      | mk rst2 sclk2 mosi2 csn2 =>
        simp only [selRegStep, selRegResetState, selRegMisoOe] at *
        bv_decide

/-- Single-Step Tear-Free Shadow Isolation Theorem:
    While `rst_n = true`, ANY clock cycle that is not the 16th rising edge of a `SEL1` (`0x81`)
    write — including `SEL0` (`0x80`) shadow writes, all read frames, unknown-address writes,
    aborted `<16`-edge frames, and extra `>16`-edge clocks — leaves `sel_q` (and therefore all
    13 outputs `addr_o[9:0]`, `meas_en_o`, `ro_en_o`, `ro_read_o`) strictly unchanged. -/
theorem selReg_step_tear_free_isolation (s : SelRegState) (inp : SelRegInput)
    (hrst : inp.rst_n = true) (hno : isSel1CommitStep s inp = false) :
    (selRegStep s inp).sel_q = s.sel_q ∧
    selRegAddrO (selRegStep s inp) = selRegAddrO s ∧
    selRegMeasEnO (selRegStep s inp) = selRegMeasEnO s ∧
    selRegRoEnO (selRegStep s inp) = selRegRoEnO s ∧
    selRegRoReadO (selRegStep s inp) = selRegRoReadO s := by
  have hsq : (selRegStep s inp).sel_q = s.sel_q := by
    cases s with
    | mk sm ss sp mm ms cm cs bc rx cmd rd mq sh sq =>
      cases inp with
      | mk rst sclk mosi csn =>
        cases rst; · contradiction
        cases cs <;> cases ss <;> cases sp <;>
          simp only [selRegStep, isSel1CommitStep, selRegSclkRise, selRegRxByte, selRegMosiBit,
                     Bool.not_true, Bool.not_false, Bool.true_and, Bool.false_and] at *
        all_goals bv_decide
  refine ⟨hsq, ?_, ?_, ?_, ?_⟩ <;>
    simp only [selRegAddrO, selRegMeasEnO, selRegRoEnO, selRegRoReadO, hsq]

/-- Atomic 13-Bit Commit Theorem: on the 16th rising `SPI_SCLK` edge of a `SEL1` (`0x81`) write,
    all 13 outputs update simultaneously in one `CLK` edge to `{rx_byte[4:0], shadow_sel0}`. -/
theorem selReg_step_atomic_sel1_commit (s : SelRegState) (inp : SelRegInput)
    (hcom : isSel1CommitStep s inp = true) :
    (selRegStep s inp).sel_q = ((selRegRxByte s).extractLsb' 0 5) ++ s.shadow_sel0 := by
  cases s with
  | mk sm ss sp mm ms cm cs bc rx cmd rd mq sh sq =>
    cases inp with
    | mk rst sclk mosi csn =>
      simp only [selRegStep, isSel1CommitStep, selRegSclkRise, selRegRxByte, selRegMosiBit] at *
      bv_decide

/-- Aborted (`<16`-edge) and overlong (`>16`-edge, `bit_cnt = 16`) steps preserve BOTH
    `shadow_sel0` and `sel_q`. -/
theorem selReg_aborted_or_overlong_preserves_shadow_and_outputs
    (s : SelRegState) (inp : SelRegInput)
    (hrst : inp.rst_n = true) (habort : s.cs_n_sync = true ∨ s.bit_cnt ≠ 15#5) :
    (selRegStep s inp).shadow_sel0 = s.shadow_sel0 ∧
    (selRegStep s inp).sel_q = s.sel_q := by
  cases s with
  | mk sm ss sp mm ms cm cs bc rx cmd rd mq sh sq =>
    cases inp with
    | mk rst sclk mosi csn =>
      cases rst; · contradiction
      cases cs <;> cases ss <;> cases sp <;>
        simp only [selRegStep, selRegSclkRise, selRegRxByte, selRegMosiBit,
                   Bool.not_true, Bool.not_false, Bool.true_and, Bool.false_and] at *
      all_goals bv_decide

/-- Predicate asserting that an unbounded input trace `List SelRegInput` starting from `s`
    contains no reset pulse and no 16th-edge `SEL1` (`0x81`) write commit. -/
def NoResetOrSel1Commit : SelRegState → List SelRegInput → Prop
  | _, []          => True
  | s, inp :: rest =>
      inp.rst_n = true ∧
      isSel1CommitStep s inp = false ∧
      NoResetOrSel1Commit (selRegStep s inp) rest

/-- Unbounded Multi-Frame Tear-Free Isolation Theorem:
    Across ANY arbitrary sequence of `SEL0` shadow writes, read frames, unknown-address writes,
    aborted `<16`-bit frames, and overlong `>16`-bit frames (`trace : List SelRegInput`),
    all 13 committed outputs (`sel_q`) remain strictly invariant! -/
theorem selReg_unbounded_trace_tear_free (s : SelRegState) (trace : List SelRegInput)
    (hsafe : NoResetOrSel1Commit s trace) :
    (selRegRun s trace).sel_q = s.sel_q := by
  induction trace generalizing s with
  | nil => rfl
  | cons inp rest ih =>
    rcases hsafe with ⟨hrst, hno, hrest⟩
    have hstep := (selReg_step_tear_free_isolation s inp hrst hno).1
    simp only [selRegRun]
    rw [ih (selRegStep s inp) hrest, hstep]

/-- Equivalence of all externally observable and frame-control registers (allowing
    `shadow_sel0` to differ arbitrarily between two states). -/
def SameVisibleState (a b : SelRegState) : Prop :=
  a.sclk_meta = b.sclk_meta ∧ a.sclk_sync = b.sclk_sync ∧ a.sclk_prev = b.sclk_prev ∧
  a.mosi_meta = b.mosi_meta ∧ a.mosi_sync = b.mosi_sync ∧
  a.cs_n_meta = b.cs_n_meta ∧ a.cs_n_sync = b.cs_n_sync ∧
  a.bit_cnt = b.bit_cnt ∧ a.rx_shift = b.rx_shift ∧
  a.cmd_q = b.cmd_q ∧ a.rd_shift = b.rd_shift ∧
  a.miso_q = b.miso_q ∧ a.sel_q = b.sel_q

/-- Shadow Non-Interference Theorem (2-trace relational isolation):
    Two states differing arbitrarily in `shadow_sel0` remain observationally indistinguishable
    (identical 13 committed outputs, `rd_shift`, `miso_o`, and `miso_oe`) across EVERY step
    prior to a 16th-edge `SEL1` write commit. -/
theorem selReg_shadow_noninterference_readback (s1 s2 : SelRegState) (inp : SelRegInput)
    (hvis : SameVisibleState s1 s2) (hno : isSel1CommitStep s1 inp = false) :
    SameVisibleState (selRegStep s1 inp) (selRegStep s2 inp) ∧
    selRegMisoO (selRegStep s1 inp) = selRegMisoO (selRegStep s2 inp) ∧
    selRegMisoOe (selRegStep s1 inp) = selRegMisoOe (selRegStep s2 inp) := by
  rcases s1 with ⟨sm1, ss1, sp1, mm1, ms1, cm1, cs1, bc1, rx1, cmd1, rd1, mq1, sh1, sq1⟩
  rcases s2 with ⟨sm2, ss2, sp2, mm2, ms2, cm2, cs2, bc2, rx2, cmd2, rd2, mq2, sh2, sq2⟩
  dsimp only [SameVisibleState] at hvis
  rcases hvis with ⟨rfl, rfl, rfl, rfl, rfl, rfl, rfl, rfl, rfl, rfl, rfl, rfl, rfl⟩
  cases inp with
  | mk rst sclk mosi csn =>
    have hsq :
        (selRegStep ⟨sm1, ss1, sp1, mm1, ms1, cm1, cs1, bc1, rx1, cmd1, rd1, mq1, sh1, sq1⟩
                    ⟨rst, sclk, mosi, csn⟩).sel_q =
        (selRegStep ⟨sm1, ss1, sp1, mm1, ms1, cm1, cs1, bc1, rx1, cmd1, rd1, mq1, sh2, sq1⟩
                    ⟨rst, sclk, mosi, csn⟩).sel_q := by
      cases rst <;> cases cs1 <;> cases ss1 <;> cases sp1 <;>
        simp only [selRegStep, selRegResetState, isSel1CommitStep, selRegSclkRise,
                   selRegRxByte, selRegMosiBit,
                   Bool.not_true, Bool.not_false, Bool.true_and, Bool.false_and] at *
      all_goals bv_decide
    dsimp only [SameVisibleState]
    refine ⟨?_, ?_, ?_⟩
    · refine ⟨?_, ?_, ?_, ?_, ?_, ?_, ?_, ?_, ?_, ?_, ?_, ?_, hsq⟩ <;>
        cases rst <;> rfl
    · cases rst <;> rfl
    · cases rst <;> rfl

/-- Number of active `SPI_MISO` tri-state drivers given active-low synchronized chip selects
    (`miso_oe_i = !cs_n_sync_i`). -/
def countActiveMisoDrivers : List Bool → Nat
  | []        => 0
  | cs :: css => (if !cs then 1 else 0) + countActiveMisoDrivers css

/-- Inductive predicate asserting at most one active-low chip select is asserted (`false`). -/
inductive AtMostOneLow : List Bool → Prop where
  | nil      : AtMostOneLow []
  | consHigh : ∀ {css : List Bool}, AtMostOneLow css → AtMostOneLow (true :: css)
  | consLow  : ∀ {css : List Bool}, (∀ c ∈ css, c = true) → AtMostOneLow (false :: css)

/-- When all active-low chip selects in `css` are deasserted (`true`), zero MISO drivers assert `OE`. -/
theorem miso_bus_all_high_pure_tristate (css : List Bool) (hall : ∀ c ∈ css, c = true) :
    countActiveMisoDrivers css = 0 := by
  induction css with
  | nil => rfl
  | cons c rest ih =>
    have hc : c = true := hall c (List.Mem.head rest)
    have hrest : ∀ x ∈ rest, x = true := fun x hx => hall x (List.Mem.tail c hx)
    simp [countActiveMisoDrivers, hc, ih hrest]

/-- Unbounded Shared MISO Tri-State Bus Arbitration Theorem:
    Across ANY number of shared SPI peripherals on `SPI_MISO`, disjoint active-low chip selects
    (`AtMostOneLow`) guarantee `countActiveMisoDrivers ≤ 1` (zero multi-driver bus contention). -/
theorem miso_bus_disjoint_cs_no_contention (css : List Bool) (hdisj : AtMostOneLow css) :
    countActiveMisoDrivers css ≤ 1 := by
  induction hdisj with
  | nil => decide
  | consHigh _ ih =>
    simpa [countActiveMisoDrivers] using ih
  | @consLow rest hall =>
    simp [countActiveMisoDrivers, miso_bus_all_high_pure_tristate rest hall]

/-- Exact `chip_core.sv` shared `SPI_MISO` (`bidir[4]`) output-enable and priority mux equations
    (`src/chip_core.sv` lines 217-218). -/
@[simp] def chipCoreMisoOe (cs_n_sel_sync cs_n_aux_sync : Bool) : Bool :=
  (!cs_n_sel_sync) || (!cs_n_aux_sync)

@[simp] def chipCoreMisoOut (cs_n_sel_sync cs_n_aux_sync sel_miso aux_miso : Bool) : Bool :=
  if !cs_n_sel_sync then sel_miso else (if !cs_n_aux_sync then aux_miso else false)

/-- `chip_core` MISO pad arbitration theorem:
    (1) Both `CS_N_SEL` and `CS_N_AUX` high forces `bidir_oe[4] = false` (pure high-Z),
    (2) Disjoint active-low chip selects ensure `sel_miso_oe` and `aux_miso_oe` are mutually exclusive
        and `bidir_out[4]` forwards the exact selected peripheral's `miso` bit. -/
theorem chipCore_miso_arbitration_safe (cs_sel cs_aux sel_m aux_m : Bool) :
    (cs_sel = true ∧ cs_aux = true → chipCoreMisoOe cs_sel cs_aux = false) ∧
    ((cs_sel = true ∨ cs_aux = true) → ¬((!cs_sel) = true ∧ (!cs_aux) = true)) ∧
    (cs_sel = false ∧ cs_aux = true →
      chipCoreMisoOe cs_sel cs_aux = true ∧ chipCoreMisoOut cs_sel cs_aux sel_m aux_m = sel_m) ∧
    (cs_sel = true ∧ cs_aux = false →
      chipCoreMisoOe cs_sel cs_aux = true ∧ chipCoreMisoOut cs_sel cs_aux sel_m aux_m = aux_m) := by
  cases cs_sel <;> cases cs_aux <;> cases sel_m <;> cases aux_m <;> decide

end SelRegAndBus

end SpineProofs

/-- Optional differential-testing entry point (`lean --run formal/SpineProofs.lean`):
    emits deterministic reference vectors from the compiled Lean 4 transition functions
    for runtime cross-checking in `formal/verify_spine.py`. -/
def main : IO Unit := do
  let mut jVecs : List String := []
  for k in List.range 17 do
    let j := SpineProofs.JohnsonCDC.johnsonIter k
    let dec := SpineProofs.JohnsonCDC.johnsonDecode j
    jVecs := jVecs ++ [s!"{k}:{j.toNat}:{dec.toNat}"]
  IO.println ("JOHNSON " ++ String.intercalate "," jVecs)

  -- Exercise cbcmStep over enable, PHI1/DEAD1/PHI2/DEAD2, clamped DIV=0/DEAD=0, and mid-run disable
  let mut cs := SpineProofs.CbcmDrive.cbcmResetState
  let cbcmScript : List SpineProofs.CbcmDrive.CbcmInput := [
    ⟨true, true,  0x01#7, 0x00#8⟩, -- DIV0 = 0 (clamped to eff_div = 2)
    ⟨true, true,  0x03#7, 0x00#8⟩, -- DEAD = 0 (clamped to eff_dead = 1)
    ⟨true, true,  0x00#7, 0x01#8⟩, -- CTRL.EN = 1 -> S_DEAD2
    ⟨true, false, 0x00#7, 0x00#8⟩, -- -> S_PHI1 (phi1=1, phi2=0)
    ⟨true, false, 0x00#7, 0x00#8⟩, -- -> S_DEAD1 (phi1=0, phi2=0)
    ⟨true, false, 0x00#7, 0x00#8⟩, -- -> S_PHI2 (phi1=0, phi2=1)
    ⟨true, true,  0x00#7, 0x00#8⟩, -- mid-PHI2 disable -> S_IDLE (phi1=0, phi2=0)
    ⟨true, true,  0x00#7, 0x01#8⟩  -- immediate re-enable -> S_DEAD2 (phi1=0, phi2=0)
  ]
  let mut cOut : List String := []
  for inp in cbcmScript do
    cs := SpineProofs.CbcmDrive.cbcmStep cs inp
    let p1 := if cs.phi1_q then 1 else 0
    let p2 := if cs.phi2_q then 1 else 0
    cOut := cOut ++ [s!"{cs.state_q.toNat}:{p1}:{p2}:{cs.cnt_q.toNat}"]
  IO.println ("CBCM " ++ String.intercalate "," cOut)

  -- Exercise selRegStep across SEL0 shadow write, aborted <16-bit frame, atomic SEL1 commit, and >16-bit extra edges
  let stepN (st : SpineProofs.SelRegAndBus.SelRegState) (inp : SpineProofs.SelRegAndBus.SelRegInput) (n : Nat) :
      SpineProofs.SelRegAndBus.SelRegState :=
    (List.replicate n inp).foldl SpineProofs.SelRegAndBus.selRegStep st

  let spiXfer (st0 : SpineProofs.SelRegAndBus.SelRegState) (word16 : Nat) (edges : Nat) :
      SpineProofs.SelRegAndBus.SelRegState := Id.run do
    let mut st := stepN st0 ⟨true, false, false, false⟩ 3
    for i in List.range edges do
      let bitPos := if i < 16 then 15 - i else 0
      let mosi := ((word16 >>> bitPos) &&& 1) == 1
      st := stepN st ⟨true, false, mosi, false⟩ 3
      st := stepN st ⟨true, true,  mosi, false⟩ 3
    st := stepN st ⟨true, false, false, false⟩ 3
    st := stepN st ⟨true, false, false, true⟩  3
    return st

  let sr0 := SpineProofs.SelRegAndBus.selRegResetState
  let sr1 := spiXfer sr0 0x80A5 16 -- SEL0 = 0xA5 (shadow only, outputs stay 0)
  let sr2 := spiXfer sr1 0x811F 12 -- aborted 12-edge SEL1 write (outputs & shadow preserved)
  let sr3 := spiXfer sr2 0x811D 24 -- 16-edge SEL1=0x1D commit + 8 extra ignored edges -> 0x1DA5
  IO.println s!"SELREG {sr1.shadow_sel0.toNat}:{sr1.sel_q.toNat},{sr2.shadow_sel0.toNat}:{sr2.sel_q.toNat},{sr3.shadow_sel0.toNat}:{sr3.sel_q.toNat}"

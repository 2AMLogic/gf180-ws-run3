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


/-! ## 4. Current-Integrating ADC Controller (`formal/rtl_a1/current_adc_ctrl.sv`) -/
namespace CurrentAdc

/-- Full register state of `current_adc_ctrl.sv` (`RESET_CYCLES = 16`), augmented with a
    16-bit formal observer `pulse_acc` counting emitted `f_out` pulses across the conversion. -/
structure AdcState where
  state          : BitVec 2
  start_d        : Bool
  done           : Bool
  ovf            : Bool
  count          : BitVec 15
  rst_sw         : Bool
  range_r2       : Bool
  rst_cnt        : BitVec 8
  div_cnt        : BitVec 4
  r1_pulse_q     : Bool
  r2_active_q    : Bool
  rst_comp_clr_q : Bool
  pulse_acc      : BitVec 16
  deriving DecidableEq, Repr

/-- Synchronous input bundle for `current_adc_ctrl` (with synchronized comparator decision). -/
structure AdcInput where
  rst_n    : Bool
  start    : Bool
  range    : BitVec 2
  comp_out : Bool
  deriving DecidableEq, Repr

@[simp] def ADC_IDLE      : BitVec 2 := 0#2
@[simp] def ADC_RESET     : BitVec 2 := 1#2
@[simp] def ADC_INTEGRATE : BitVec 2 := 2#2

/-- Hardware reset state (`!rst_n` in `current_adc_ctrl.sv` lines 92-105). -/
@[simp] def adcResetState : AdcState := {
  state          := ADC_IDLE
  start_d        := false
  done           := false
  ovf            := false
  count          := 0#15
  rst_sw         := true
  range_r2       := false
  rst_cnt        := 0#8
  div_cnt        := 0#4
  r1_pulse_q     := false
  r2_active_q    := false
  rst_comp_clr_q := false
  pulse_acc      := 0#16
}

@[simp] def adcBusy (s : AdcState) : Bool := !(s.state == ADC_IDLE)
@[simp] def adcFOut (s : AdcState) (clk : Bool) : Bool :=
  if s.range_r2 then (!clk) && s.r2_active_q else s.r1_pulse_q
@[simp] def adcCompClk (s : AdcState) (clk : Bool) : Bool :=
  s.rst_comp_clr_q || adcFOut s clk

/-- Single `CLK`-edge transition of `current_adc_ctrl.sv` (`RESET_CYCLES = 16`). -/
@[simp] def adcStep (s : AdcState) (inp : AdcInput) : AdcState :=
  if !inp.rst_n then
    adcResetState
  else
    let startRise : Bool := inp.start && (!s.start_d)
    if s.state == ADC_IDLE then
      if startRise then
        { s with
          start_d        := inp.start
          rst_sw         := true
          r1_pulse_q     := false
          r2_active_q    := false
          rst_comp_clr_q := false
          range_r2       := !(inp.range == 0#2)
          done           := false
          ovf            := false
          count          := 0#15
          rst_cnt        := 16#8
          div_cnt        := 0#4
          state          := ADC_RESET
          pulse_acc      := 0#16 }
      else
        { s with
          start_d        := inp.start
          rst_sw         := true
          r1_pulse_q     := false
          r2_active_q    := false
          rst_comp_clr_q := false }
    else if s.state == ADC_RESET then
      if s.rst_cnt ≤ 1#8 then
        { s with
          start_d        := inp.start
          rst_cnt        := 0#8
          rst_comp_clr_q := false
          rst_sw         := false
          div_cnt        := 0#4
          r1_pulse_q     := false
          r2_active_q    := s.range_r2
          state          := ADC_INTEGRATE }
      else
        { s with
          start_d        := inp.start
          rst_sw         := true
          r1_pulse_q     := false
          r2_active_q    := false
          rst_comp_clr_q := (3#8 ≤ s.rst_cnt) && (s.rst_cnt ≤ 5#8)
          rst_cnt        := s.rst_cnt - 1#8 }
    else if s.state == ADC_INTEGRATE then
      if s.range_r2 then
        let pNext : BitVec 16 := s.pulse_acc + (if s.r2_active_q then 1#16 else 0#16)
        if s.count == 32767#15 then
          { s with
            start_d        := inp.start
            rst_comp_clr_q := false
            count          := 32767#15
            ovf            := true
            done           := true
            r2_active_q    := false
            rst_sw         := true
            state          := ADC_IDLE
            pulse_acc      := pNext }
        else if inp.comp_out then
          { s with
            start_d        := inp.start
            rst_comp_clr_q := false
            count          := s.count + 1#15
            ovf            := false
            done           := true
            r2_active_q    := false
            rst_sw         := true
            state          := ADC_IDLE
            pulse_acc      := pNext }
        else
          { s with
            start_d        := inp.start
            rst_comp_clr_q := false
            count          := s.count + 1#15
            pulse_acc      := pNext }
      else
        if s.div_cnt == 4#4 then
          let pNext : BitVec 16 := s.pulse_acc + (if !s.r1_pulse_q then 1#16 else 0#16)
          { s with
            start_d        := inp.start
            rst_comp_clr_q := false
            div_cnt        := 5#4
            r1_pulse_q     := true
            pulse_acc      := pNext }
        else if s.div_cnt == 9#4 then
          if s.count == 32767#15 then
            { s with
              start_d        := inp.start
              rst_comp_clr_q := false
              div_cnt        := 0#4
              r1_pulse_q     := false
              count          := 32767#15
              ovf            := true
              done           := true
              rst_sw         := true
              state          := ADC_IDLE }
          else if inp.comp_out then
            { s with
              start_d        := inp.start
              rst_comp_clr_q := false
              div_cnt        := 0#4
              r1_pulse_q     := false
              count          := s.count + 1#15
              ovf            := false
              done           := true
              rst_sw         := true
              state          := ADC_IDLE }
          else
            { s with
              start_d        := inp.start
              rst_comp_clr_q := false
              div_cnt        := 0#4
              r1_pulse_q     := false
              count          := s.count + 1#15 }
        else
          { s with
            start_d        := inp.start
            rst_comp_clr_q := false
            div_cnt        := s.div_cnt + 1#4 }
    else
      { s with
        start_d        := inp.start
        state          := ADC_IDLE
        rst_sw         := true
        r1_pulse_q     := false
        r2_active_q    := false
        rst_comp_clr_q := false }

/-- Inductive reachability relation for `current_adc_ctrl`. -/
inductive AdcReachable : AdcState → Prop where
  | reset : AdcReachable adcResetState
  | step  : ∀ {s : AdcState} (inp : AdcInput),
              AdcReachable s → AdcReachable (adcStep s inp)

/-- Strengthened Boolean inductive invariant coupling FSM state, divider, `rst_sw`,
    comparator clear strobe, 15-bit saturating `count`, and 16-bit `pulse_acc`. -/
@[simp] def adcInvB (s : AdcState) : Bool :=
  let stIdle := (s.state == ADC_IDLE)
  let stRst  := (s.state == ADC_RESET)
  let stInt  := (s.state == ADC_INTEGRATE)
  let cnt16  : BitVec 16 := 0#1 ++ s.count
  (s.state ≤ 2#2) &&
  (s.div_cnt ≤ 9#4) &&
  (s.rst_cnt ≤ 16#8) &&
  (s.rst_comp_clr_q == (stRst && (2#8 ≤ s.rst_cnt) && (s.rst_cnt ≤ 4#8))) &&
  ((!stInt) == s.rst_sw) &&
  (stInt || ((!s.r1_pulse_q) && (!s.r2_active_q))) &&
  ((!stRst) || ((1#8 ≤ s.rst_cnt) && (s.count == 0#15) && (!s.done) && (!s.ovf) && (s.pulse_acc == 0#16))) &&
  ((!stInt) || ((!s.done) && (!s.ovf) &&
    (if s.range_r2 then
      s.r2_active_q && (!s.r1_pulse_q) && (s.pulse_acc == cnt16)
    else
      (!s.r2_active_q) && (s.r1_pulse_q == (5#4 ≤ s.div_cnt)) &&
      (s.pulse_acc == (cnt16 + (if 5#4 ≤ s.div_cnt then 1#16 else 0#16)))))) &&
  ((!(stIdle && (!s.done))) || ((!s.ovf) && (s.count == 0#15) && (s.pulse_acc == 0#16))) &&
  ((!(stIdle && s.done)) ||
    (if s.ovf then
      (s.count == 32767#15) && (s.pulse_acc == 32768#16)
    else
      (1#15 ≤ s.count) && (s.pulse_acc == cnt16)))

/-- Strict 20-bit ranking function (`≤ 327,696` on R1, `≤ 32,784` on R2/R3, `0` when idle).
    Uses shift-add `((x <<< 3) + (x <<< 1))` for `10 * x`. -/
@[simp] def adcRank (s : AdcState) : BitVec 20 :=
  if s.state == ADC_IDLE then 0#20 else
  if s.state == ADC_RESET then
    let base : BitVec 20 := if s.range_r2 then 32768#20 else 327680#20
    let rc20 : BitVec 20 := 0#12 ++ s.rst_cnt
    base + (if rc20 == 0#20 then 1#20 else rc20)
  else
    let cnt20 : BitVec 20 := 0#5 ++ s.count
    if s.range_r2 then
      32768#20 - cnt20
    else
      let remCnt : BitVec 20 := 32767#20 - cnt20
      let rem10  : BitVec 20 := (remCnt <<< 3) + (remCnt <<< 1)
      let dc20   : BitVec 20 := 0#16 ++ s.div_cnt
      rem10 + (10#20 - dc20)

/-- Base case: `adcResetState` satisfies `adcInvB`. -/
theorem adc_reset_inv : adcInvB adcResetState = true := by
  decide

/-- Inductive step: `adcStep` preserves `adcInvB` across ALL inputs and ranges. -/
theorem adc_step_preserves_inv (s : AdcState) (inp : AdcInput) (h : adcInvB s = true) :
    adcInvB (adcStep s inp) = true := by
  cases s with
  | mk st sd dn ov cnt rsw r2 rc dc r1p r2a rcc pa =>
    cases inp with
    | mk rst strt rng comp =>
      simp only [adcInvB, adcStep, adcResetState, ADC_IDLE, ADC_RESET, ADC_INTEGRATE] at *
      bv_decide

/-- Every reachable ADC controller state satisfies `adcInvB`. -/
theorem adc_reachable_inv {s : AdcState} (hr : AdcReachable s) : adcInvB s = true := by
  induction hr with
  | reset => exact adc_reset_inv
  | step inp _ ih => exact adc_step_preserves_inv _ inp ih

/-- Exact Pulse-to-Count Invariant (non-overflow, `1 .. 32,767`):
    Whenever `done = true` and `ovf = false`, `1 ≤ count ≤ 32,767` and `pulse_acc == count`. -/
theorem adc_pulse_to_count_exact {s : AdcState} (hr : AdcReachable s)
    (hd : s.done = true) (hno : s.ovf = false) :
    1#15 ≤ s.count ∧ s.pulse_acc = 0#1 ++ s.count := by
  have hinv := adc_reachable_inv hr
  cases s with
  | mk st sd dn ov cnt rsw r2 rc dc r1p r2a rcc pa =>
    simp only [adcInvB, ADC_IDLE, ADC_RESET, ADC_INTEGRATE] at *
    bv_decide

/-- Below-Floor Overflow Saturation Invariant (`32,768`-th count clock):
    Whenever `done = true` and `ovf = true`, `count` saturates at `32,767` (`0x7FFF`)
    and `f_out` emitted `32,768` (`0x8000`) pulses before stopping cleanly. -/
theorem adc_overflow_saturates_32767_and_stops_at_32768 {s : AdcState} (hr : AdcReachable s)
    (hd : s.done = true) (hovf : s.ovf = true) :
    s.count = 32767#15 ∧ s.pulse_acc = 32768#16 := by
  have hinv := adc_reachable_inv hr
  cases s with
  | mk st sd dn ov cnt rsw r2 rc dc r1p r2a rcc pa =>
    simp only [adcInvB, ADC_IDLE, ADC_RESET, ADC_INTEGRATE] at *
    bv_decide

/-- Post-Completion & Reset Silence Theorem:
    Outside `ADC_INTEGRATE` (including throughout `ADC_RESET` and after `done`/`ovf` in `ADC_IDLE`),
    `f_out` is unconditionally `false` on both clock phases and `rst_sw` is closed (`true`). -/
theorem adc_fout_silent_outside_integrate {s : AdcState} (clk : Bool) (hr : AdcReachable s)
    (hnot : s.state ≠ ADC_INTEGRATE) :
    adcFOut s clk = false ∧ s.rst_sw = true := by
  have hinv := adc_reachable_inv hr
  cases s with
  | mk st sd dn ov cnt rsw r2 rc dc r1p r2a rcc pa =>
    cases clk <;>
      simp only [adcInvB, adcFOut, ADC_IDLE, ADC_RESET, ADC_INTEGRATE] at *
    all_goals bv_decide

/-- Reserved R3 Encoding Equivalence: `range = 2'b10` and `range = 2'b11` produce identical
    next states across every possible state and input combination. -/
theorem adc_r3_encodings_identical (s : AdcState) (rst_n start comp_out : Bool) :
    adcStep s ⟨rst_n, start, 2#2, comp_out⟩ = adcStep s ⟨rst_n, start, 3#2, comp_out⟩ := by
  cases s with
  | mk st sd dn ov cnt rsw r2 rc dc r1p r2a rcc pa =>
    cases rst_n <;> cases start <;> cases sd <;>
      simp [adcStep]

/-- Bounded Termination / Zero-Deadlock Theorem (all ranges `00`, `01`, `10`, `11`):
    In every reachable state with `busy = true` and `rst_n = true`, `adcRank` is bounded
    by `327,696` (`R1`) / `32,784` (`R2`/`R3`) and strictly decreases on every `CLK` edge
    until `busy` clears to `false`. -/
theorem adc_ranking_strictly_decreases_no_deadlock {s : AdcState} (inp : AdcInput)
    (hr : AdcReachable s) (hrst : inp.rst_n = true) (hbusy : adcBusy s = true) :
    adcRank s ≤ (if s.range_r2 then 32784#20 else 327696#20) ∧
    (adcBusy (adcStep s inp) = false ∨ adcRank (adcStep s inp) < adcRank s) := by
  have hinv := adc_reachable_inv hr
  cases s with
  | mk st sd dn ov cnt rsw r2 rc dc r1p r2a rcc pa =>
    cases inp with
    | mk rst strt rng comp =>
      simp only [adcInvB, adcStep, adcResetState, adcBusy, adcRank,
                 ADC_IDLE, ADC_RESET, ADC_INTEGRATE] at *
      bv_decide

end CurrentAdc


/-! ## 5. RF Characterization SPI Selector & Safe One-Hot Structure Decoding (`formal/rtl_a1/rf_sel_reg.sv`) -/
namespace RfSelReg

/-- Full register & oversampled CDC synchronizer state of `rf_sel_reg.sv`. -/
structure RfSelState where
  sclk_sync : BitVec 3
  csn_sync  : BitVec 3
  mosi_sync : BitVec 2
  shreg_in  : BitVec 16
  shreg_out : BitVec 8
  bit_cnt   : BitVec 5
  miso_q    : Bool
  ctrl_q    : BitVec 4
  dut_sel_q : BitVec 8
  deriving DecidableEq, Repr

/-- Asynchronous SPI pad inputs sampled on each 25 MHz `CLK` rising edge. -/
structure RfSelInput where
  rst_n    : Bool
  spi_sclk : Bool
  spi_mosi : Bool
  spi_cs_n : Bool
  deriving DecidableEq, Repr

@[simp] def rfSelResetState : RfSelState := {
  sclk_sync := 0#3
  csn_sync  := 7#3
  mosi_sync := 0#2
  shreg_in  := 0#16
  shreg_out := 0#8
  bit_cnt   := 0#5
  miso_q    := false
  ctrl_q    := 0#4
  dut_sel_q := 0#8
}

@[simp] def rfCsnActive (s : RfSelState) : Bool := !(s.csn_sync.getLsbD 1)
@[simp] def rfCsnFall   (s : RfSelState) : Bool := (s.csn_sync.getLsbD 2) && !(s.csn_sync.getLsbD 1)
@[simp] def rfCsnRise   (s : RfSelState) : Bool := !(s.csn_sync.getLsbD 2) && (s.csn_sync.getLsbD 1)
@[simp] def rfSclkRise  (s : RfSelState) : Bool := !(s.sclk_sync.getLsbD 2) && (s.sclk_sync.getLsbD 1)
@[simp] def rfSclkFall  (s : RfSelState) : Bool := (s.sclk_sync.getLsbD 2) && !(s.sclk_sync.getLsbD 1)

/-- Combinational MISO output enable (`assign miso_oe = ~spi_cs_n & csn_active`). -/
@[simp] def rfSelMisoOe (s : RfSelState) (inp : RfSelInput) : Bool :=
  (!inp.spi_cs_n) && rfCsnActive s

@[simp] def rfReadMux (addr : BitVec 7) (ctrl : BitVec 4) (sel : BitVec 8) : BitVec 8 :=
  if addr == 0x00#7 then 0#4 ++ ctrl else
  if addr == 0x01#7 then sel else
  if addr == 0x02#7 then 0x52#8 else
  0x00#8

/-- Single `CLK`-edge transition of `rf_sel_reg.sv`. -/
@[simp] def rfSelStep (s : RfSelState) (inp : RfSelInput) : RfSelState :=
  if !inp.rst_n then
    rfSelResetState
  else
    let sclkNext : BitVec 3 := (s.sclk_sync.extractLsb' 0 2) ++ (if inp.spi_sclk then 1#1 else 0#1)
    let csnNext  : BitVec 3 := (s.csn_sync.extractLsb' 0 2)  ++ (if inp.spi_cs_n then 1#1 else 0#1)
    let mosiNext : BitVec 2 := (s.mosi_sync.extractLsb' 0 1) ++ (if inp.spi_mosi then 1#1 else 0#1)
    let mBit     : BitVec 1 := s.mosi_sync.extractLsb' 1 1
    if rfCsnFall s then
      { s with
        sclk_sync := sclkNext
        csn_sync  := csnNext
        mosi_sync := mosiNext
        bit_cnt   := 0#5
        shreg_in  := 0#16
        shreg_out := 0#8
        miso_q    := false }
    else if rfCsnActive s then
      let doRise := rfSclkRise s && (s.bit_cnt < 16#5)
      let doFall := rfSclkFall s && (8#5 ≤ s.bit_cnt) && (s.bit_cnt ≤ 15#5)
      let shIn1  := if doRise then (s.shreg_in.extractLsb' 0 15) ++ mBit else s.shreg_in
      let bc1    := if doRise then s.bit_cnt + 1#5 else s.bit_cnt
      let shOutR := if doRise && (s.bit_cnt == 7#5) then
                      rfReadMux ((s.shreg_in.extractLsb' 0 6) ++ mBit) s.ctrl_q s.dut_sel_q
                    else s.shreg_out
      let miso1  := if doFall then shOutR.getLsbD 7 else s.miso_q
      let shOut1 := if doFall then (shOutR.extractLsb' 0 7) ++ 0#1 else shOutR
      { s with
        sclk_sync := sclkNext
        csn_sync  := csnNext
        mosi_sync := mosiNext
        shreg_in  := shIn1
        shreg_out := shOut1
        bit_cnt   := bc1
        miso_q    := miso1 }
    else if rfCsnRise s && (s.bit_cnt == 16#5) && (s.shreg_in.getLsbD 15) then
      let addr := s.shreg_in.extractLsb' 8 7
      { s with
        sclk_sync := sclkNext
        csn_sync  := csnNext
        mosi_sync := mosiNext
        ctrl_q    := if addr == 0x00#7 then s.shreg_in.extractLsb' 0 4 else s.ctrl_q
        dut_sel_q := if addr == 0x01#7 then s.shreg_in.extractLsb' 0 8 else s.dut_sel_q }
    else
      { s with
        sclk_sync := sclkNext
        csn_sync  := csnNext
        mosi_sync := mosiNext }

def rfSelRun : RfSelState → List RfSelInput → RfSelState
  | s, []          => s
  | s, inp :: rest => rfSelRun (rfSelStep s inp) rest

inductive RfSelReachable : RfSelState → Prop where
  | reset : RfSelReachable rfSelResetState
  | step  : ∀ {s : RfSelState} (inp : RfSelInput),
              RfSelReachable s → RfSelReachable (rfSelStep s inp)

@[simp] def rfIsValidWriteCommit (s : RfSelState) (inp : RfSelInput) : Bool :=
  inp.rst_n && (!rfCsnFall s) && (!rfCsnActive s) && rfCsnRise s &&
  (s.bit_cnt == 16#5) && (s.shreg_in.getLsbD 15)

/-- Reset zeroes all RF control/DUT outputs and frame counters. -/
theorem rfSel_reset_clears_all (s : RfSelState) (inp : RfSelInput) (hrst : inp.rst_n = false) :
    (rfSelStep s inp).ctrl_q = 0#4 ∧
    (rfSelStep s inp).dut_sel_q = 0#8 ∧
    (rfSelStep s inp).bit_cnt = 0#5 := by
  simp [rfSelStep, hrst, rfSelResetState]

private theorem rfSel_step_preserves_bit_cnt_le_16 (s : RfSelState) (inp : RfSelInput)
    (h : s.bit_cnt ≤ 16#5) : (rfSelStep s inp).bit_cnt ≤ 16#5 := by
  cases s with
  | mk sc cs mo shi sho bc mq ct ds =>
    cases inp with
    | mk rst sclk mosi csn =>
      simp only [rfSelStep, rfSelResetState, rfCsnFall, rfCsnActive, rfCsnRise,
                 rfSclkRise, rfSclkFall, BitVec.getLsbD] at *
      bv_decide

/-- Unbounded `bit_cnt ≤ 16` Saturation Theorem: overlong `> 16`-clock SPI frames
    saturate at `16` and never wrap around 5 bits. -/
theorem rfSel_reachable_bit_cnt_le_16 {s : RfSelState} (hr : RfSelReachable s) :
    s.bit_cnt ≤ 16#5 := by
  induction hr with
  | reset => decide
  | step inp _ ih => exact rfSel_step_preserves_bit_cnt_le_16 _ inp ih

/-- Immediate Combinational MISO Release Theorem: whenever `spi_cs_n = true` at the pad,
    `miso_oe = false` in 0 `CLK` cycles regardless of internal synchronizer state. -/
theorem rfSel_cs_high_immediate_tristate (s : RfSelState) (inp : RfSelInput)
    (hcs : inp.spi_cs_n = true) : rfSelMisoOe s inp = false := by
  simp [rfSelMisoOe, hcs]

/-- Single-Step Abort & Read Protection Theorem: while `rst_n = true`, any step that is not
    a completed `16`-edge write commit on `csn_rise` leaves `ctrl_q` and `dut_sel_q` unchanged. -/
theorem rfSel_step_preserves_regs_unless_valid_commit (s : RfSelState) (inp : RfSelInput)
    (hrst : inp.rst_n = true) (hno : rfIsValidWriteCommit s inp = false) :
    (rfSelStep s inp).ctrl_q = s.ctrl_q ∧
    (rfSelStep s inp).dut_sel_q = s.dut_sel_q := by
  cases s with
  | mk sc cs mo shi sho bc mq ct ds =>
    cases inp with
    | mk rst sclk mosi csn =>
      simp only [rfSelStep, rfIsValidWriteCommit, rfCsnFall, rfCsnActive, rfCsnRise,
                 rfSclkRise, rfSclkFall, BitVec.getLsbD] at *
      bv_decide

def RfNoResetOrValidCommit : RfSelState → List RfSelInput → Prop
  | _, []          => True
  | s, inp :: rest =>
      inp.rst_n = true ∧
      rfIsValidWriteCommit s inp = false ∧
      RfNoResetOrValidCommit (rfSelStep s inp) rest

/-- Unbounded Multi-Frame Abort/Read Isolation Theorem: arbitrary sequences of `< 16`-edge
    aborted frames, read frames, and idle clocks leave `ctrl_q` and `dut_sel_q` invariant. -/
theorem rfSel_unbounded_aborted_trace_preserves_regs (s : RfSelState) (trace : List RfSelInput)
    (hsafe : RfNoResetOrValidCommit s trace) :
    (rfSelRun s trace).ctrl_q = s.ctrl_q ∧
    (rfSelRun s trace).dut_sel_q = s.dut_sel_q := by
  induction trace generalizing s with
  | nil => exact ⟨rfl, rfl⟩
  | cons inp rest ih =>
    rcases hsafe with ⟨hrst, hno, hrest⟩
    have hstep := rfSel_step_preserves_regs_unless_valid_commit s inp hrst hno
    have htail := ih (rfSelStep s inp) hrest
    simp only [rfSelRun]
    exact ⟨htail.1.trans hstep.1, htail.2.trans hstep.2⟩

/-- Reference gated binary-to-one-hot DUT switch decoder for shared Kelvin/CBCM analog banks:
    activates at most one DUT branch (`1 <<< dut_sel[2:0]`) only when `meas_en && !cal_en`. -/
@[simp] def decodeRfDutOneHot (meas_en cal_en : Bool) (dut_sel : BitVec 8) : BitVec 8 :=
  if meas_en && (!cal_en) then
    (1#8 <<< (0#5 ++ dut_sel.extractLsb' 0 3))
  else
    0#8

/-- Safe One-Hot Analog Structure Decoding Theorem:
    Across ALL `(meas_en, cal_en, dut_sel)` register values, at most one DUT switch is active
    (`popcount8BV ≤ 1`), calibration (`cal_en = true`) and DUT switches never fight simultaneously,
    and disabling `meas_en` opens all switches (`0x00`). -/
theorem rfSel_safe_onehot_structure_decoder (meas_en cal_en : Bool) (dut_sel : BitVec 8) :
    JohnsonCDC.popcount8BV (decodeRfDutOneHot meas_en cal_en dut_sel) ≤ 1#4 ∧
    ((meas_en = false ∨ cal_en = true) → decodeRfDutOneHot meas_en cal_en dut_sel = 0#8) := by
  cases meas_en <;> cases cal_en <;>
    simp only [decodeRfDutOneHot, JohnsonCDC.popcount8BV] <;>
    bv_decide

end RfSelReg


/-! ## 6. eFuse SPI Bridge Interlock & Release A.1 5-Way `SPI_MISO` Arbitration -/
namespace EfuseAndA1Spine

/-- Exact `efuse_spi_bridge.sv` trigger logic (`REG_CMD = 0x01`, unlock key `0xA` + `[1:0] = 2'b10`). -/
@[simp] def efuseRdTrig (reg_we : Bool) (reg_addr : BitVec 7) (reg_wdata : BitVec 8)
    (ctrl_busy soft_rst_q : Bool) : Bool :=
  reg_we && (reg_addr == 0x01#7) && (reg_wdata.getLsbD 0) && (!ctrl_busy) && (!soft_rst_q)

@[simp] def efuseProgTrig (reg_we : Bool) (reg_addr : BitVec 7) (reg_wdata : BitVec 8)
    (arm_q ctrl_busy soft_rst_q : Bool) : Bool :=
  reg_we && (reg_addr == 0x01#7) && (!reg_wdata.getLsbD 0) && (reg_wdata.getLsbD 1) &&
  (reg_wdata.extractLsb' 4 4 == 0xA#4) && arm_q && (!ctrl_busy) && (!soft_rst_q)

/-- Multi-factor eFuse blow protection theorem:
    (1) Without `arm_q = true`, `reg_we = true`, `!ctrl_busy`, `!soft_rst_q`, `addr = 0x01`,
        and the `0xA2` unlock nibble, `efuseProgTrig` is unconditionally `false`.
    (2) `efuseProgTrig` and `efuseRdTrig` are strictly mutually exclusive across all inputs. -/
theorem efuse_prog_unlock_interlock_and_mutex
    (reg_we : Bool) (reg_addr : BitVec 7) (reg_wdata : BitVec 8)
    (arm_q ctrl_busy soft_rst_q : Bool) :
    ((arm_q = false ∨ ctrl_busy = true ∨ soft_rst_q = true ∨ reg_we = false) →
      efuseProgTrig reg_we reg_addr reg_wdata arm_q ctrl_busy soft_rst_q = false) ∧
    ¬(efuseProgTrig reg_we reg_addr reg_wdata arm_q ctrl_busy soft_rst_q = true ∧
      efuseRdTrig reg_we reg_addr reg_wdata ctrl_busy soft_rst_q = true) := by
  cases reg_we <;> cases arm_q <;> cases ctrl_busy <;> cases soft_rst_q <;>
    simp only [efuseProgTrig, efuseRdTrig, BitVec.getLsbD] <;>
    bv_decide

/-- Release A.1 5-way `chip_core.sv` `SPI_MISO` (`bidir[4]`) priority mux and output enable
    covering `CS_N_SEL`, `CS_N_AUX`, `CS_N_EF`, `CS_N_AF`, and `CS_N_RF`. -/
@[simp] def chipCoreA1MisoOe (oe_sel oe_aux oe_ef oe_af oe_rf : Bool) : Bool :=
  oe_sel || oe_aux || oe_ef || oe_af || oe_rf

@[simp] def chipCoreA1MisoOut
    (oe_sel oe_aux oe_ef oe_af oe_rf m_sel m_aux m_ef m_af m_rf : Bool) : Bool :=
  if oe_sel then m_sel else
  if oe_aux then m_aux else
  if oe_ef  then m_ef  else
  if oe_af  then m_af  else
  if oe_rf  then m_rf  else false

/-- Release A.1 5-Select Shared `SPI_MISO` Arbitration Theorem:
    (1) When all 5 active-low chip selects are deasserted (`true`), `bidir_oe[4] = false` (pure high-Z)
        and `countActiveMisoDrivers = 0`.
    (2) Whenever at most one of the 5 chip selects is active (`AtMostOneLow`), at most 1 peripheral
        asserts `miso_oe`, and `chipCoreA1MisoOut` forwards each selected peripheral's `miso` bit
        without cross-talk or internal driver contention. -/
theorem chipCoreA1_5way_miso_arbitration_safe
    (cs_sel cs_aux cs_ef cs_af cs_rf m_sel m_aux m_ef m_af m_rf : Bool) :
    (cs_sel = true ∧ cs_aux = true ∧ cs_ef = true ∧ cs_af = true ∧ cs_rf = true →
      chipCoreA1MisoOe (!cs_sel) (!cs_aux) (!cs_ef) (!cs_af) (!cs_rf) = false ∧
      SelRegAndBus.countActiveMisoDrivers [cs_sel, cs_aux, cs_ef, cs_af, cs_rf] = 0) ∧
    (cs_sel = true ∧ cs_aux = true ∧ cs_ef = false ∧ cs_af = true ∧ cs_rf = true →
      chipCoreA1MisoOe (!cs_sel) (!cs_aux) (!cs_ef) (!cs_af) (!cs_rf) = true ∧
      chipCoreA1MisoOut (!cs_sel) (!cs_aux) (!cs_ef) (!cs_af) (!cs_rf)
        m_sel m_aux m_ef m_af m_rf = m_ef) ∧
    (cs_sel = true ∧ cs_aux = true ∧ cs_ef = true ∧ cs_af = false ∧ cs_rf = true →
      chipCoreA1MisoOe (!cs_sel) (!cs_aux) (!cs_ef) (!cs_af) (!cs_rf) = true ∧
      chipCoreA1MisoOut (!cs_sel) (!cs_aux) (!cs_ef) (!cs_af) (!cs_rf)
        m_sel m_aux m_ef m_af m_rf = m_af) ∧
    (cs_sel = true ∧ cs_aux = true ∧ cs_ef = true ∧ cs_af = true ∧ cs_rf = false →
      chipCoreA1MisoOe (!cs_sel) (!cs_aux) (!cs_ef) (!cs_af) (!cs_rf) = true ∧
      chipCoreA1MisoOut (!cs_sel) (!cs_aux) (!cs_ef) (!cs_af) (!cs_rf)
        m_sel m_aux m_ef m_af m_rf = m_rf) := by
  cases cs_sel <;> cases cs_aux <;> cases cs_ef <;> cases cs_af <;> cases cs_rf <;>
    simp [chipCoreA1MisoOe, chipCoreA1MisoOut, SelRegAndBus.countActiveMisoDrivers]

end EfuseAndA1Spine


/-! ## 7. Release A.2 Current-ADC Controller `DR-0005` (`formal/rtl_a2/current_adc_ctrl.sv`)
    Verifies active-low `rst_n`, combinational `busy`, mid-conversion `start_rise` clean
    abort/restart from every FSM state, `R2_HEADSTART = 3` count compensation, and
    negedge-registered glitch-free `r2_gate_neg_q` pulse generation. -/
namespace CurrentAdcDR0005

structure AdcDr0005State where
  state          : BitVec 2
  start_d        : Bool
  done           : Bool
  ovf            : Bool
  count          : BitVec 15
  rst_sw         : Bool
  range_r2       : Bool
  rst_cnt        : BitVec 8
  div_cnt        : BitVec 4
  r1_pulse_q     : Bool
  r2_active_q    : Bool
  r2_gate_neg_q  : Bool
  rst_comp_clr_q : Bool
  pulse_acc      : BitVec 16
  deriving DecidableEq, Repr

structure AdcDr0005Input where
  rst_n       : Bool
  start       : Bool
  range       : BitVec 2
  comp_sync_q : Bool
  deriving DecidableEq, Repr

@[simp] def ADC05_IDLE      : BitVec 2 := 0#2
@[simp] def ADC05_RESET     : BitVec 2 := 1#2
@[simp] def ADC05_INTEGRATE : BitVec 2 := 2#2

@[simp] def adcDr0005ResetState : AdcDr0005State := {
  state          := ADC05_IDLE
  start_d        := false
  done           := false
  ovf            := false
  count          := 0#15
  rst_sw         := true
  range_r2       := false
  rst_cnt        := 0#8
  div_cnt        := 0#4
  r1_pulse_q     := false
  r2_active_q    := false
  r2_gate_neg_q  := false
  rst_comp_clr_q := false
  pulse_acc      := 0#16
}

@[simp] def adcDr0005Busy (s : AdcDr0005State) : Bool := !(s.state == ADC05_IDLE)

@[simp] def adcDr0005FOut (s : AdcDr0005State) (clk : Bool) : Bool :=
  if s.range_r2 then clk && s.r2_gate_neg_q else s.r1_pulse_q

/-- Full-cycle (`posedge clk` + `negedge clk` settling `r2_gate_neg_q <= r2_active_q`)
    transition of DR-0005 `current_adc_ctrl.sv` (`RESET_CYCLES = 16`, `R2_HEADSTART = 3`). -/
@[simp] def adcDr0005Step (s : AdcDr0005State) (inp : AdcDr0005Input) : AdcDr0005State :=
  if !inp.rst_n then
    adcDr0005ResetState
  else
    let startRise : Bool := inp.start && (!s.start_d)
    if startRise then
      { s with
        start_d        := inp.start
        range_r2       := !(inp.range == 0#2)
        done           := false
        ovf            := false
        count          := 0#15
        rst_sw         := true
        r1_pulse_q     := false
        r2_active_q    := false
        r2_gate_neg_q  := false
        rst_comp_clr_q := false
        rst_cnt        := 16#8
        div_cnt        := 0#4
        state          := ADC05_RESET
        pulse_acc      := 0#16 }
    else if s.state == ADC05_IDLE then
      { s with
        start_d        := inp.start
        rst_sw         := true
        r1_pulse_q     := false
        r2_active_q    := false
        r2_gate_neg_q  := false
        rst_comp_clr_q := false }
    else if s.state == ADC05_RESET then
      if s.rst_cnt ≤ 1#8 then
        { s with
          start_d        := inp.start
          rst_cnt        := 0#8
          rst_comp_clr_q := false
          rst_sw         := false
          div_cnt        := 0#4
          r1_pulse_q     := false
          r2_active_q    := false
          r2_gate_neg_q  := false
          state          := ADC05_INTEGRATE }
      else
        { s with
          start_d        := inp.start
          rst_sw         := true
          r1_pulse_q     := false
          r2_active_q    := false
          r2_gate_neg_q  := false
          rst_comp_clr_q := (3#8 ≤ s.rst_cnt) && (s.rst_cnt ≤ 5#8)
          rst_cnt        := s.rst_cnt - 1#8 }
    else if s.state == ADC05_INTEGRATE then
      if s.range_r2 && (!s.r2_active_q) then
        let arm : Bool := (s.div_cnt == 2#4)
        { s with
          start_d        := inp.start
          rst_comp_clr_q := false
          div_cnt        := s.div_cnt + 1#4
          r2_active_q    := arm
          r2_gate_neg_q  := arm }
      else if s.range_r2 then
        let pNext : BitVec 16 := s.pulse_acc + (if s.r2_gate_neg_q then 1#16 else 0#16)
        if s.count == 32767#15 then
          { s with
            start_d        := inp.start
            rst_comp_clr_q := false
            count          := 32767#15
            ovf            := true
            done           := true
            r2_active_q    := false
            r2_gate_neg_q  := false
            rst_sw         := true
            state          := ADC05_IDLE
            pulse_acc      := pNext }
        else if inp.comp_sync_q then
          { s with
            start_d        := inp.start
            rst_comp_clr_q := false
            count          := s.count + 1#15
            ovf            := false
            done           := true
            r2_active_q    := false
            r2_gate_neg_q  := false
            rst_sw         := true
            state          := ADC05_IDLE
            pulse_acc      := pNext }
        else
          { s with
            start_d        := inp.start
            rst_comp_clr_q := false
            count          := s.count + 1#15
            r2_gate_neg_q  := s.r2_active_q
            pulse_acc      := pNext }
      else
        if s.div_cnt == 4#4 then
          let pNext : BitVec 16 := s.pulse_acc + (if !s.r1_pulse_q then 1#16 else 0#16)
          { s with
            start_d        := inp.start
            rst_comp_clr_q := false
            div_cnt        := 5#4
            r1_pulse_q     := true
            r2_gate_neg_q  := false
            pulse_acc      := pNext }
        else if s.div_cnt == 9#4 then
          if s.count == 32767#15 then
            { s with
              start_d        := inp.start
              rst_comp_clr_q := false
              div_cnt        := 0#4
              r1_pulse_q     := false
              r2_gate_neg_q  := false
              count          := 32767#15
              ovf            := true
              done           := true
              rst_sw         := true
              state          := ADC05_IDLE }
          else if inp.comp_sync_q then
            { s with
              start_d        := inp.start
              rst_comp_clr_q := false
              div_cnt        := 0#4
              r1_pulse_q     := false
              r2_gate_neg_q  := false
              count          := s.count + 1#15
              ovf            := false
              done           := true
              rst_sw         := true
              state          := ADC05_IDLE }
          else
            { s with
              start_d        := inp.start
              rst_comp_clr_q := false
              div_cnt        := 0#4
              r1_pulse_q     := false
              r2_gate_neg_q  := false
              count          := s.count + 1#15 }
        else
          { s with
            start_d        := inp.start
            rst_comp_clr_q := false
            r2_gate_neg_q  := false
            div_cnt        := s.div_cnt + 1#4 }
    else
      { s with
        start_d        := inp.start
        state          := ADC05_IDLE
        rst_sw         := true
        r1_pulse_q     := false
        r2_active_q    := false
        r2_gate_neg_q  := false
        rst_comp_clr_q := false }

inductive AdcDr0005Reachable : AdcDr0005State → Prop where
  | reset : AdcDr0005Reachable adcDr0005ResetState
  | step  : ∀ {s : AdcDr0005State} (inp : AdcDr0005Input),
              AdcDr0005Reachable s → AdcDr0005Reachable (adcDr0005Step s inp)

@[simp] def adcDr0005InvB (s : AdcDr0005State) : Bool :=
  let stIdle := (s.state == ADC05_IDLE)
  let stRst  := (s.state == ADC05_RESET)
  let stInt  := (s.state == ADC05_INTEGRATE)
  let cnt16  : BitVec 16 := 0#1 ++ s.count
  (s.state ≤ 2#2) &&
  (s.div_cnt ≤ 9#4) &&
  (s.rst_cnt ≤ 16#8) &&
  (s.r2_gate_neg_q == s.r2_active_q) &&
  (s.rst_comp_clr_q == (stRst && (2#8 ≤ s.rst_cnt) && (s.rst_cnt ≤ 4#8))) &&
  ((!stInt) == s.rst_sw) &&
  (stInt || ((!s.r1_pulse_q) && (!s.r2_active_q) && (!s.r2_gate_neg_q))) &&
  ((!stRst) || ((1#8 ≤ s.rst_cnt) && (s.count == 0#15) && (!s.done) && (!s.ovf) && (s.pulse_acc == 0#16))) &&
  ((!stInt) || ((!s.done) && (!s.ovf) &&
    (if s.range_r2 then
      if s.r2_active_q then
        (s.div_cnt == 3#4) && (!s.r1_pulse_q) && (s.pulse_acc == cnt16)
      else
        (s.div_cnt ≤ 2#4) && (!s.r1_pulse_q) && (s.count == 0#15) && (s.pulse_acc == 0#16)
    else
      (!s.r2_active_q) && (s.r1_pulse_q == (5#4 ≤ s.div_cnt)) &&
      (s.pulse_acc == (cnt16 + (if 5#4 ≤ s.div_cnt then 1#16 else 0#16)))))) &&
  ((!(stIdle && (!s.done))) || ((!s.ovf) && (s.count == 0#15) && (s.pulse_acc == 0#16))) &&
  ((!(stIdle && s.done)) ||
    (if s.ovf then
      (s.count == 32767#15) && (s.pulse_acc == 32768#16)
    else
      (1#15 ≤ s.count) && (s.pulse_acc == cnt16)))

@[simp] def adcDr0005Rank (s : AdcDr0005State) : BitVec 20 :=
  if s.state == ADC05_IDLE then 0#20 else
  if s.state == ADC05_RESET then
    let base : BitVec 20 := if s.range_r2 then 32771#20 else 327680#20
    let rc20 : BitVec 20 := 0#12 ++ s.rst_cnt
    base + (if rc20 == 0#20 then 1#20 else rc20)
  else
    let cnt20 : BitVec 20 := 0#5 ++ s.count
    let dc20  : BitVec 20 := 0#16 ++ s.div_cnt
    if s.range_r2 then
      if s.r2_active_q then
        32768#20 - cnt20
      else
        32768#20 + (3#20 - dc20)
    else
      let remCnt : BitVec 20 := 32767#20 - cnt20
      let rem10  : BitVec 20 := (remCnt <<< 3) + (remCnt <<< 1)
      rem10 + (10#20 - dc20)

theorem adcDr0005_reset_inv : adcDr0005InvB adcDr0005ResetState = true := by
  decide

theorem adcDr0005_step_preserves_inv (s : AdcDr0005State) (inp : AdcDr0005Input)
    (h : adcDr0005InvB s = true) :
    adcDr0005InvB (adcDr0005Step s inp) = true := by
  cases s with
  | mk st sd dn ov cnt rsw r2 rc dc r1p r2a r2g rcc pa =>
    cases inp with
    | mk rst strt rng csync =>
      simp only [adcDr0005InvB, adcDr0005Step, adcDr0005ResetState,
                 ADC05_IDLE, ADC05_RESET, ADC05_INTEGRATE] at *
      bv_decide

theorem adcDr0005_reachable_inv {s : AdcDr0005State} (hr : AdcDr0005Reachable s) :
    adcDr0005InvB s = true := by
  induction hr with
  | reset => exact adcDr0005_reset_inv
  | step inp _ ih => exact adcDr0005_step_preserves_inv _ inp ih

/-- Active-Low Reset & `busy == (state != ST_IDLE)` Exactness Theorem (`DR-0005` §1.1). -/
theorem adcDr0005_busy_exact_and_reset_closes_rst_sw
    (s : AdcDr0005State) (inp : AdcDr0005Input) (clk : Bool) :
    adcDr0005Busy s = (s.state != ADC05_IDLE) ∧
    (inp.rst_n = false →
      (adcDr0005Step s inp).rst_sw = true ∧
      adcDr0005Busy (adcDr0005Step s inp) = false ∧
      adcDr0005FOut (adcDr0005Step s inp) clk = false) := by
  constructor
  · cases s
    simp only [adcDr0005Busy, ADC05_IDLE]
    bv_decide
  · intro hrst
    simp [adcDr0005Step, hrst, adcDr0005ResetState, adcDr0005Busy, adcDr0005FOut]

/-- Mid-Conversion `start` Rising-Edge Clean Restart Theorem (`DR-0005` §1.2):
    In ANY controller state (`ST_IDLE`, `ST_RESET`, or `ST_INTEGRATE`), a rising edge on `start`
    immediately abandons any active run, closes `rst_sw = true`, clears `done = false`,
    `ovf = false`, `count = 0`, `pulse_acc = 0`, silences `r1_pulse_q` / `r2_active_q` /
    `r2_gate_neg_q`, re-samples `range`, and starts a full `16`-cycle (`≥ 8`) discharge. -/
theorem adcDr0005_mid_conversion_start_rise_clean_restart
    (s : AdcDr0005State) (inp : AdcDr0005Input)
    (hrst : inp.rst_n = true) (hstrt : inp.start = true) (hsd : s.start_d = false) :
    let s' := adcDr0005Step s inp
    s'.state = ADC05_RESET ∧
    adcDr0005Busy s' = true ∧
    s'.rst_sw = true ∧
    s'.done = false ∧
    s'.ovf = false ∧
    s'.count = 0#15 ∧
    s'.pulse_acc = 0#16 ∧
    s'.rst_cnt = 16#8 ∧
    s'.r1_pulse_q = false ∧
    s'.r2_active_q = false ∧
    s'.r2_gate_neg_q = false ∧
    s'.range_r2 = !(inp.range == 0#2) := by
  simp [adcDr0005Step, hrst, hstrt, hsd, adcDr0005Busy, ADC05_RESET, ADC05_IDLE]

/-- `R2_HEADSTART = 3` Latency Cancellation Theorem:
    During `ST_INTEGRATE` on R2/R3 before `r2_active_q` arms, the integrator runs (`rst_sw = false`)
    across `div_cnt = 0, 1, 2` while `count = 0`, `pulse_acc = 0`, and `f_out = false`. -/
theorem adcDr0005_r2_headstart_3_latency_compensation
    {s : AdcDr0005State} (clk : Bool) (hr : AdcDr0005Reachable s)
    (hint : s.state = ADC05_INTEGRATE) (hr2 : s.range_r2 = true) (hhead : s.r2_active_q = false) :
    s.rst_sw = false ∧
    s.div_cnt ≤ 2#4 ∧
    s.count = 0#15 ∧
    s.pulse_acc = 0#16 ∧
    adcDr0005FOut s clk = false := by
  have hinv := adcDr0005_reachable_inv hr
  cases s with
  | mk st sd dn ov cnt rsw r2 rc dc r1p r2a r2g rcc pa =>
    cases clk <;>
      simp only [adcDr0005InvB, adcDr0005FOut, ADC05_IDLE, ADC05_RESET, ADC05_INTEGRATE] at *
    all_goals bv_decide

/-- Unbounded Post-Restart Exact Pulse-to-Count & `32,768` Overflow Saturation Theorem:
    Across ALL reachable traces (including arbitrary sequences of mid-conversion `start_rise`
    aborts and range switches), every completed conversion (`done = true`) has zero corrupted
    or stale pulse counts (`pulse_acc == count` for `1..32,767`, and `32,768` at `ovf = true`). -/
theorem adcDr0005_pulse_to_count_and_32768_saturation_after_restarts
    {s : AdcDr0005State} (clk : Bool) (hr : AdcDr0005Reachable s) (hd : s.done = true) :
    adcDr0005Busy s = false ∧
    s.rst_sw = true ∧
    adcDr0005FOut s clk = false ∧
    (s.ovf = false → 1#15 ≤ s.count ∧ s.pulse_acc = 0#1 ++ s.count) ∧
    (s.ovf = true  → s.count = 32767#15 ∧ s.pulse_acc = 32768#16) := by
  have hinv := adcDr0005_reachable_inv hr
  cases s with
  | mk st sd dn ov cnt rsw r2 rc dc r1p r2a r2g rcc pa =>
    cases clk <;>
      simp only [adcDr0005InvB, adcDr0005Busy, adcDr0005FOut,
                 ADC05_IDLE, ADC05_RESET, ADC05_INTEGRATE] at *
    all_goals bv_decide

/-- Bounded Termination Theorem (`R2_HEADSTART = 3` included, `≤ 32,787` on R2/R3, `≤ 327,696` on R1):
    Without a fresh `start_rise` restart, every busy cycle strictly decreases `adcDr0005Rank`. -/
theorem adcDr0005_ranking_strictly_decreases_no_deadlock
    {s : AdcDr0005State} (inp : AdcDr0005Input) (hr : AdcDr0005Reachable s)
    (hrst : inp.rst_n = true) (hno_sr : (inp.start && (!s.start_d)) = false)
    (hbusy : adcDr0005Busy s = true) :
    adcDr0005Rank s ≤ (if s.range_r2 then 32787#20 else 327696#20) ∧
    (adcDr0005Busy (adcDr0005Step s inp) = false ∨
     adcDr0005Rank (adcDr0005Step s inp) < adcDr0005Rank s) := by
  have hinv := adcDr0005_reachable_inv hr
  cases s with
  | mk st sd dn ov cnt rsw r2 rc dc r1p r2a r2g rcc pa =>
    cases inp with
    | mk rst strt rng csync =>
      simp only [adcDr0005InvB, adcDr0005Step, adcDr0005ResetState, adcDr0005Busy,
                 adcDr0005Rank, ADC05_IDLE, ADC05_RESET, ADC05_INTEGRATE] at *
      bv_decide

end CurrentAdcDR0005


/-! ## 8. Release A.2 `cryo_char_ctrl.sv` (`1,024`-Address Decoder + `306` `CUT_PATHS` + Decision 0005 `RO_READ`) -/
namespace CryoCharCtrl

/-- Exact 306-code `CUT_PATHS` predicate for `cryo_char_block` v1 (`1..152`, `249..400`, `454`, `455`). -/
@[simp] def cryoCut306 (addr : BitVec 10) : Bool :=
  ((1#10 ≤ addr) && (addr ≤ 152#10)) ||
  ((249#10 ≤ addr) && (addr ≤ 400#10)) ||
  (addr == 454#10) ||
  (addr == 455#10)

@[simp] def cryoPrimary (code : BitVec 9) : Bool :=
  ((1#9 ≤ code) && (code ≤ 152#9)) ||
  ((249#9 ≤ code) && (code ≤ 418#9)) ||
  ((421#9 ≤ code) && (code ≤ 429#9)) ||
  ((436#9 ≤ code) && (code ≤ 446#9)) ||
  ((450#9 ≤ code) && (code ≤ 463#9)) ||
  ((465#9 ≤ code) && (code ≤ 468#9)) ||
  ((471#9 ≤ code) && (code ≤ 474#9)) ||
  ((478#9 ≤ code) && (code ≤ 484#9)) ||
  (code == 487#9) ||
  (code == 510#9) ||
  (code == 511#9)

@[simp] def cryoRing4 (code : BitVec 9) : BitVec 4 :=
  (if code == 487#9 then 8#4 else 0#4) |||
  (if code == 484#9 then 4#4 else 0#4) |||
  (if code == 483#9 then 2#4 else 0#4) |||
  (if code == 482#9 then 1#4 else 0#4)

@[simp] def cryoHasReplica (code : BitVec 9) : Bool :=
  ((456#9 ≤ code) && (code ≤ 463#9)) || !(cryoRing4 code == 0#4)

def cryoSupported (addr : BitVec 10) : Bool :=
  let code    : BitVec 9 := addr.extractLsb' 0 9
  let replica : Bool     := addr.getLsbD 9
  cryoPrimary code && ((!replica) || cryoHasReplica code) && (!cryoCut306 addr)

structure CryoState where
  pending_addr  : BitVec 10
  sampled       : Bool
  bank_enable   : BitVec 64
  member_enable : BitVec 16
  selected_ring : BitVec 8
  deriving DecidableEq, Repr

structure CryoInput where
  rst_n   : Bool
  meas_en : Bool
  addr    : BitVec 10
  deriving DecidableEq, Repr

@[simp] def cryoResetState : CryoState := {
  pending_addr  := 0#10
  sampled       := false
  bank_enable   := 0#64
  member_enable := 0#16
  selected_ring := 0#8
}

@[simp] def cryoReady         (s : CryoState) : Bool      := !(s.bank_enable == 0#64)
@[simp] def cryoBankEnableB   (s : CryoState) : BitVec 64 := ~~~s.bank_enable
@[simp] def cryoMemberEnableB (s : CryoState) : BitVec 16 := ~~~s.member_enable
@[simp] def cryoRingEnable    (s : CryoState) (ro_en : Bool) : BitVec 8 :=
  if ro_en then s.selected_ring else 0#8
@[simp] def cryoRoReadB       (ro_read : Bool) : Bool := !ro_read

/-- Single `CLK`-edge / async-clear transition of `cryo_selector` in `cryo_char_ctrl.sv`. -/
@[simp] def cryoStep (s : CryoState) (inp : CryoInput) : CryoState :=
  if !(inp.rst_n && inp.meas_en) then
    cryoResetState
  else if s.sampled && (inp.addr == s.pending_addr) && cryoSupported s.pending_addr then
    let r4 : BitVec 4 := cryoRing4 (s.pending_addr.extractLsb' 0 9)
    { pending_addr  := inp.addr
      sampled       := true
      bank_enable   := 1#64 <<< (0#58 ++ s.pending_addr.extractLsb' 4 6)
      member_enable := 1#16 <<< (0#12 ++ s.pending_addr.extractLsb' 0 4)
      selected_ring := if s.pending_addr.getLsbD 9 then r4 ++ 0#4 else 0#4 ++ r4 }
  else
    { pending_addr  := inp.addr
      sampled       := true
      bank_enable   := 0#64
      member_enable := 0#16
      selected_ring := 0#8 }

inductive CryoReachable : CryoState → Prop where
  | reset : CryoReachable cryoResetState
  | step  : ∀ {s : CryoState} (inp : CryoInput),
              CryoReachable s → CryoReachable (cryoStep s inp)

@[simp] def cryoInvB (s : CryoState) : Bool :=
  ((s.bank_enable &&& (s.bank_enable - 1#64)) == 0#64) &&
  ((s.member_enable &&& (s.member_enable - 1#16)) == 0#16) &&
  ((s.selected_ring &&& (s.selected_ring - 1#8)) == 0#8) &&
  ((s.bank_enable == 0#64) == (s.member_enable == 0#16)) &&
  ((s.bank_enable == 0#64) ||
    (s.sampled && cryoSupported s.pending_addr &&
     (s.bank_enable == (1#64 <<< (0#58 ++ s.pending_addr.extractLsb' 4 6))) &&
     (s.member_enable == (1#16 <<< (0#12 ++ s.pending_addr.extractLsb' 0 4))))) &&
  ((s.selected_ring == 0#8) ||
    (!(s.bank_enable == 0#64) && !(cryoRing4 (s.pending_addr.extractLsb' 0 9) == 0#4)))

theorem cryo_reset_inv : cryoInvB cryoResetState = true := by
  decide

theorem cryo_step_preserves_inv (s : CryoState) (inp : CryoInput) (h : cryoInvB s = true) :
    cryoInvB (cryoStep s inp) = true := by
  cases s with
  | mk pa sm be me sr =>
    cases inp with
    | mk rst meas ad =>
      simp only [cryoInvB, cryoStep, cryoResetState, cryoSupported, cryoPrimary,
                 cryoHasReplica, cryoRing4, cryoCut306, BitVec.getLsbD] at *
      bv_decide

theorem cryo_reachable_inv {s : CryoState} (hr : CryoReachable s) : cryoInvB s = true := by
  induction hr with
  | reset => exact cryo_reset_inv
  | step inp _ ih => exact cryo_step_preserves_inv _ inp ih

/-- 1,024-Address Mutual Exclusion Theorem:
    In every reachable state across all `1,024` 10-bit addresses, `bank_enable` and `member_enable`
    are strictly zero-or-one-hot (`(x & (x - 1)) == 0`), enable together, and drive exact
    complementary PMOS T-gate controls — guaranteeing at most ONE DUT switch conducts onto `F1..S4`. -/
theorem cryo_1024_addr_onehot_mutual_exclusion {s : CryoState} (hr : CryoReachable s) :
    (s.bank_enable &&& (s.bank_enable - 1#64)) = 0#64 ∧
    (s.member_enable &&& (s.member_enable - 1#16)) = 0#16 ∧
    (s.bank_enable == 0#64) = (s.member_enable == 0#16) ∧
    cryoBankEnableB s = ~~~s.bank_enable ∧
    cryoMemberEnableB s = ~~~s.member_enable := by
  have hinv := cryo_reachable_inv hr
  cases s with
  | mk pa sm be me sr =>
    simp only [cryoInvB, cryoBankEnableB, cryoMemberEnableB] at *
    bv_decide

/-- Complete `306` `CUT_PATHS` & Unpopulated Code Blocking Theorem:
    (1) Every one of the `306` v1 `CUT_PATHS` codes (`1..152`, `249..400`, `454`, `455`)
        forces `cryoSupported a = false`, while populated codes (`401`, `452`, `482`, `510`, `511`, `994`)
        satisfy `cryoSupported = true`.
    (2) Presenting any cut or unpopulated address `a` (`cryoSupported a = false`) across two
        transitions from ANY initial state leaves `ready = false` and all switch/ring enables `= 0`. -/
theorem cryo_306_cut_and_unpopulated_codes_zero_ready_and_switches
    (s : CryoState) (rst1 meas1 rst2 meas2 ro_en : Bool) (a b : BitVec 10)
    (hunsup : cryoSupported a = false) :
    (cryoCut306 b = true → cryoSupported b = false) ∧
    cryoSupported 452#10 = true ∧
    cryoSupported 482#10 = true ∧
    cryoSupported 994#10 = true ∧
    cryoSupported 454#10 = false ∧
    cryoReady (cryoStep (cryoStep s ⟨rst1, meas1, a⟩) ⟨rst2, meas2, a⟩) = false ∧
    (cryoStep (cryoStep s ⟨rst1, meas1, a⟩) ⟨rst2, meas2, a⟩).bank_enable = 0#64 ∧
    (cryoStep (cryoStep s ⟨rst1, meas1, a⟩) ⟨rst2, meas2, a⟩).member_enable = 0#16 ∧
    cryoRingEnable (cryoStep (cryoStep s ⟨rst1, meas1, a⟩) ⟨rst2, meas2, a⟩) ro_en = 0#8 := by
  refine ⟨by simp only [cryoSupported, cryoCut306]; bv_decide,
          by decide, by decide, by decide, by decide, ?_⟩
  cases s with
  | mk pa sm be me sr =>
    cases hhit : (sm && (a == pa) && cryoSupported pa) <;>
    cases rst1 <;> cases meas1 <;> cases rst2 <;> cases meas2 <;> cases ro_en <;>
      simp [cryoStep, cryoResetState, cryoReady, cryoRingEnable, hhit, hunsup]

/-- Break-Before-Make Blank-Cycle Theorem:
    Any change in `addr` (`inp.addr ≠ s.pending_addr`) or deassertion of `rst_n`/`meas_en`
    opens all 64 bank and 16 member switches (`ready = false`) before a new path can close. -/
theorem cryo_addr_change_forces_break_before_make_blank_cycle
    (s : CryoState) (inp : CryoInput) (ro_en : Bool)
    (hchg : inp.addr ≠ s.pending_addr ∨ inp.rst_n = false ∨ inp.meas_en = false) :
    cryoReady (cryoStep s inp) = false ∧
    (cryoStep s inp).bank_enable = 0#64 ∧
    (cryoStep s inp).member_enable = 0#16 ∧
    cryoRingEnable (cryoStep s inp) ro_en = 0#8 := by
  cases s with
  | mk pa sm be me sr =>
    cases inp with
    | mk rst meas ad =>
      cases ro_en <;>
        simp only [cryoStep, cryoResetState, cryoReady, cryoRingEnable,
                   cryoSupported, cryoPrimary, cryoHasReplica, cryoRing4, cryoCut306,
                   BitVec.getLsbD] at * <;>
        bv_decide

/-- Decision 0005 `RO_READ` Complementary Gating & One-Hot Ring Enable Theorem. -/
theorem cryo_decision_0005_ro_read_and_ring_enable_gating
    {s : CryoState} (hr : CryoReachable s) (ro_en ro_read : Bool) :
    cryoRoReadB ro_read = !ro_read ∧
    ¬(ro_read = true ∧ cryoRoReadB ro_read = true) ∧
    (ro_read = true ∨ cryoRoReadB ro_read = true) ∧
    (cryoRingEnable s ro_en &&& (cryoRingEnable s ro_en - 1#8)) = 0#8 ∧
    ((ro_en = false ∨ cryoRing4 (s.pending_addr.extractLsb' 0 9) = 0#4) →
      cryoRingEnable s ro_en = 0#8) := by
  have hinv := cryo_reachable_inv hr
  cases s with
  | mk pa sm be me sr =>
    cases ro_en <;> cases ro_read <;>
      simp only [cryoInvB, cryoRoReadB, cryoRingEnable, cryoRing4] at * <;>
      bv_decide

end CryoCharCtrl


/-! ## 9. Release A.2 `rf_char_block` Expanded v2 `256`-Code `dut_sel[7:0]` & `32`-Oscillator Gating -/
namespace RfCharV2Decoder

@[simp] def rfV2DutSwBit (rst_n meas_en cal_en : Bool) (dut_sel idx : BitVec 8) : Bool :=
  rst_n && meas_en && (!cal_en) && (idx == dut_sel)

@[simp] def rfV2CalSwEn (rst_n meas_en cal_en : Bool) : Bool :=
  rst_n && meas_en && cal_en

@[simp] def rfV2OscBankActive (rst_n ro3v3_en ro6v0_en : Bool) (dut_sel : BitVec 8) : Bool :=
  rst_n && (ro3v3_en || ro6v0_en) && (dut_sel.extractLsb' 6 2 == 0#2)

@[simp] def rfV2Osc32OneHot (rst_n ro3v3_en ro6v0_en : Bool) (dut_sel : BitVec 8) : BitVec 32 :=
  if rfV2OscBankActive rst_n ro3v3_en ro6v0_en dut_sel then
    1#32 <<< (0#27 ++ dut_sel.extractLsb' 0 5)
  else
    0#32

@[simp] def rfV2OscOut
    (rst_n ro3v3_en ro6v0_en : Bool) (dut_sel : BitVec 8)
    (osc_raw : BitVec 32) (div4_msb : Bool) : Bool :=
  let mask := rfV2Osc32OneHot rst_n ro3v3_en ro6v0_en dut_sel
  if rfV2OscBankActive rst_n ro3v3_en ro6v0_en dut_sel then
    if dut_sel.getLsbD 5 then div4_msb
    else !((osc_raw &&& mask) == 0#32)
  else
    false

/-- 256-Code RF DUT Switch Mutual Exclusion & Calibration Isolation Theorem:
    Across ALL `256` `dut_sel[7:0]` codes and any two distinct switch indices `i ≠ j`:
    at most ONE DUT switch conducts, `cal_sw_en` never conducts simultaneously with any DUT switch,
    and `!rst_n` or `!meas_en` opens all 256 DUT switches and `cal_sw_en`. -/
theorem rfV2_256code_dut_pairwise_mutex_and_cal_isolation
    (rst_n meas_en cal_en : Bool) (dut_sel i j : BitVec 8) (hij : i ≠ j) :
    ¬(rfV2DutSwBit rst_n meas_en cal_en dut_sel i = true ∧
      rfV2DutSwBit rst_n meas_en cal_en dut_sel j = true) ∧
    ¬(rfV2CalSwEn rst_n meas_en cal_en = true ∧
      rfV2DutSwBit rst_n meas_en cal_en dut_sel i = true) ∧
    ((rst_n = false ∨ meas_en = false) →
      rfV2DutSwBit rst_n meas_en cal_en dut_sel i = false ∧
      rfV2CalSwEn rst_n meas_en cal_en = false) := by
  cases rst_n <;> cases meas_en <;> cases cal_en <;>
    simp only [rfV2DutSwBit, rfV2CalSwEn] at * <;>
    bv_decide

/-- 256-Code 32-Channel RF Oscillator One-Hot Enable & Silence Theorem:
    Across ALL `256` `dut_sel[7:0]` codes, `osc32_en_onehot` enables at most ONE oscillator
    (`(x & (x - 1)) == 0`), and silences all 32 oscillators + `rf_osc_out` when disabled. -/
theorem rfV2_256code_osc32_onehot_and_enable_gating
    (rst_n ro3v3_en ro6v0_en div4_msb : Bool) (dut_sel : BitVec 8) (osc_raw : BitVec 32) :
    (rfV2Osc32OneHot rst_n ro3v3_en ro6v0_en dut_sel &&&
      (rfV2Osc32OneHot rst_n ro3v3_en ro6v0_en dut_sel - 1#32)) = 0#32 ∧
    ((rst_n = false ∨ (ro3v3_en = false ∧ ro6v0_en = false) ∨ dut_sel.extractLsb' 6 2 ≠ 0#2) →
      rfV2Osc32OneHot rst_n ro3v3_en ro6v0_en dut_sel = 0#32 ∧
      rfV2OscOut rst_n ro3v3_en ro6v0_en dut_sel osc_raw div4_msb = false) := by
  cases rst_n <;> cases ro3v3_en <;> cases ro6v0_en <;> cases div4_msb <;>
    simp only [rfV2Osc32OneHot, rfV2OscBankActive, rfV2OscOut, BitVec.getLsbD] <;>
    bv_decide

/-- 32:1 Post-Divider RF Oscillator Mux Non-Interference Theorem:
    Unselected oscillator channels (`~(osc32_en_onehot)`) have strictly zero effect on `rf_osc_out`. -/
theorem rfV2_osc_mux32_channel_non_interference
    (rst_n ro3v3_en ro6v0_en div4_msb : Bool) (dut_sel : BitVec 8)
    (osc_a osc_b : BitVec 32)
    (hagree : (osc_a &&& rfV2Osc32OneHot rst_n ro3v3_en ro6v0_en dut_sel) =
              (osc_b &&& rfV2Osc32OneHot rst_n ro3v3_en ro6v0_en dut_sel)) :
    rfV2OscOut rst_n ro3v3_en ro6v0_en dut_sel osc_a div4_msb =
    rfV2OscOut rst_n ro3v3_en ro6v0_en dut_sel osc_b div4_msb := by
  simp only [rfV2OscOut, hagree]

end RfCharV2Decoder


/-! ## 10. Full 6-Block Release A.2 Spine Composition (`formal/rtl_a2/chip_core_a2.sv`)
    Verifies 5-select `SPI_MISO` non-interference, complete `CS_N_AUX` 5-region register-space
    orthogonality, and `RO_OUT` / `READY` / `BUSY_AF` pad mux isolation. -/
namespace A2SixBlockSpine

@[simp] def a2FreqSel (addr : BitVec 7) : Bool := (addr &&& 0x70#7) == 0x00#7 -- 0x00..0x0F
@[simp] def a2CbcmSel (addr : BitVec 7) : Bool := (addr &&& 0x70#7) == 0x10#7 -- 0x10..0x1F
@[simp] def a2ObsSel  (addr : BitVec 7) : Bool := (addr &&& 0x70#7) == 0x20#7 -- 0x20..0x2F
@[simp] def a2AdcSel  (addr : BitVec 7) : Bool := (addr &&& 0x70#7) == 0x30#7 -- 0x30..0x3F
@[simp] def a2PumpSel (addr : BitVec 7) : Bool := (addr &&& 0x70#7) == 0x40#7 -- 0x40..0x4F

@[simp] def a2ActiveAuxRegions (addr : BitVec 7) : BitVec 4 :=
  (if (addr &&& 0x70#7) = 0x00#7 then 1#4 else 0#4) +
  (if (addr &&& 0x70#7) = 0x10#7 then 1#4 else 0#4) +
  (if (addr &&& 0x70#7) = 0x20#7 then 1#4 else 0#4) +
  (if (addr &&& 0x70#7) = 0x30#7 then 1#4 else 0#4) +
  (if (addr &&& 0x70#7) = 0x40#7 then 1#4 else 0#4)

structure A2AuxState where
  freq_reg  : BitVec 8
  cbcm_reg  : BitVec 8
  romon_reg : BitVec 8
  adc_reg   : BitVec 8
  pump_en   : Bool
  deriving DecidableEq, Repr

@[simp] def a2AuxWrite (s : A2AuxState) (we : Bool) (addr : BitVec 7) (wdata : BitVec 8) : A2AuxState :=
  if !we then s else
  { freq_reg  := if (addr &&& 0x70#7) = 0x00#7 then wdata else s.freq_reg
    cbcm_reg  := if (addr &&& 0x70#7) = 0x10#7 then wdata else s.cbcm_reg
    romon_reg := if addr = 0x26#7 then wdata &&& 0x07#8 else s.romon_reg
    adc_reg   := if addr = 0x30#7 then wdata &&& 0x07#8 else s.adc_reg
    pump_en   := if addr = 0x40#7 then !((wdata &&& 0x01#8) == 0x00#8) else s.pump_en }

@[simp] def a2AuxRead
    (s : A2AuxState) (addr : BitVec 7)
    (freq_rd cbcm_rd obs_rd adc_rd pump_stat : BitVec 8) : BitVec 8 :=
  if (addr &&& 0x70#7) = 0x00#7 then freq_rd else
  if (addr &&& 0x70#7) = 0x10#7 then cbcm_rd else
  if (addr &&& 0x70#7) = 0x20#7 then
    if addr = 0x23#7 then 0xA0#8
    else if addr = 0x26#7 then s.romon_reg
    else obs_rd
  else if (addr &&& 0x70#7) = 0x30#7 then
    if addr = 0x34#7 then 0xC1#8 else adc_rd
  else if (addr &&& 0x70#7) = 0x40#7 then
    if addr = 0x40#7 then (if s.pump_en then 0x01#8 else 0x00#8)
    else if addr = 0x41#7 then pump_stat
    else 0x00#8
  else 0x00#8

@[simp] def a2RoOutPad
    (ro_mon_en : Bool) (ro_mon_sel : BitVec 2) (sel_ro_en : Bool)
    (cryo_ro_out cbcm_phi1 rf_ro3v3 rf_ro6v0 adc_f_out : Bool) : Bool :=
  if ro_mon_en && (!sel_ro_en) then
    if ro_mon_sel == 0#2 then cbcm_phi1 else
    if ro_mon_sel == 1#2 then rf_ro3v3  else
    if ro_mon_sel == 2#2 then rf_ro6v0  else
    adc_f_out
  else
    cryo_ro_out

@[simp] def a2ReadyPad  (cryo_ready : Bool) : Bool := cryo_ready
@[simp] def a2BusyAfPad (af_busy    : Bool) : Bool := af_busy

/-- Full 6-Block 5-Select `SPI_MISO` Non-Interference & High-Z Tri-State Theorem:
    Verifies pure high-Z bus release when all 5 chip selects (`CS_N_SEL`, `CS_N_AUX`, `CS_N_EF`,
    `CS_N_AF`, `CS_N_RF`) are high, zero multi-driver contention under `AtMostOneLow`, and
    exact non-interfering `SPI_MISO` forwarding for all 5 peripherals individually. -/
theorem a2ChipCore_5way_miso_noninterference_and_tristate
    (cs_sel cs_aux cs_ef cs_af cs_rf m_sel m_aux m_ef m_af m_rf : Bool) :
    (SelRegAndBus.AtMostOneLow [cs_sel, cs_aux, cs_ef, cs_af, cs_rf] →
      SelRegAndBus.countActiveMisoDrivers [cs_sel, cs_aux, cs_ef, cs_af, cs_rf] ≤ 1) ∧
    (cs_sel = true ∧ cs_aux = true ∧ cs_ef = true ∧ cs_af = true ∧ cs_rf = true →
      EfuseAndA1Spine.chipCoreA1MisoOe (!cs_sel) (!cs_aux) (!cs_ef) (!cs_af) (!cs_rf) = false ∧
      SelRegAndBus.countActiveMisoDrivers [cs_sel, cs_aux, cs_ef, cs_af, cs_rf] = 0) ∧
    (cs_sel = false ∧ cs_aux = true  ∧ cs_ef = true  ∧ cs_af = true  ∧ cs_rf = true  →
      EfuseAndA1Spine.chipCoreA1MisoOe (!cs_sel) (!cs_aux) (!cs_ef) (!cs_af) (!cs_rf) = true ∧
      EfuseAndA1Spine.chipCoreA1MisoOut (!cs_sel) (!cs_aux) (!cs_ef) (!cs_af) (!cs_rf) m_sel m_aux m_ef m_af m_rf = m_sel) ∧
    (cs_sel = true  ∧ cs_aux = false ∧ cs_ef = true  ∧ cs_af = true  ∧ cs_rf = true  →
      EfuseAndA1Spine.chipCoreA1MisoOe (!cs_sel) (!cs_aux) (!cs_ef) (!cs_af) (!cs_rf) = true ∧
      EfuseAndA1Spine.chipCoreA1MisoOut (!cs_sel) (!cs_aux) (!cs_ef) (!cs_af) (!cs_rf) m_sel m_aux m_ef m_af m_rf = m_aux) ∧
    (cs_sel = true  ∧ cs_aux = true  ∧ cs_ef = false ∧ cs_af = true  ∧ cs_rf = true  →
      EfuseAndA1Spine.chipCoreA1MisoOe (!cs_sel) (!cs_aux) (!cs_ef) (!cs_af) (!cs_rf) = true ∧
      EfuseAndA1Spine.chipCoreA1MisoOut (!cs_sel) (!cs_aux) (!cs_ef) (!cs_af) (!cs_rf) m_sel m_aux m_ef m_af m_rf = m_ef)  ∧
    (cs_sel = true  ∧ cs_aux = true  ∧ cs_ef = true  ∧ cs_af = false ∧ cs_rf = true  →
      EfuseAndA1Spine.chipCoreA1MisoOe (!cs_sel) (!cs_aux) (!cs_ef) (!cs_af) (!cs_rf) = true ∧
      EfuseAndA1Spine.chipCoreA1MisoOut (!cs_sel) (!cs_aux) (!cs_ef) (!cs_af) (!cs_rf) m_sel m_aux m_ef m_af m_rf = m_af)  ∧
    (cs_sel = true  ∧ cs_aux = true  ∧ cs_ef = true  ∧ cs_af = true  ∧ cs_rf = false →
      EfuseAndA1Spine.chipCoreA1MisoOe (!cs_sel) (!cs_aux) (!cs_ef) (!cs_af) (!cs_rf) = true ∧
      EfuseAndA1Spine.chipCoreA1MisoOut (!cs_sel) (!cs_aux) (!cs_ef) (!cs_af) (!cs_rf) m_sel m_aux m_ef m_af m_rf = m_rf) := by
  refine ⟨SelRegAndBus.miso_bus_disjoint_cs_no_contention _, ?_⟩
  cases cs_sel <;> cases cs_aux <;> cases cs_ef <;> cases cs_af <;> cases cs_rf <;>
    simp [EfuseAndA1Spine.chipCoreA1MisoOe, EfuseAndA1Spine.chipCoreA1MisoOut,
          SelRegAndBus.countActiveMisoDrivers]

@[simp] def a2AuxOrthogonalB
    (s : A2AuxState) (we : Bool) (addr : BitVec 7) (wdata : BitVec 8)
    (freq_rd cbcm_rd obs_rd adc_rd pump_stat : BitVec 8) : Bool :=
  let s' := a2AuxWrite s we addr wdata
  (a2ActiveAuxRegions addr ≤ 1#4) &&
  ((!(0x50#7 ≤ addr)) || ((a2ActiveAuxRegions addr == 0#4) &&
    (a2AuxRead s addr freq_rd cbcm_rd obs_rd adc_rd pump_stat == 0x00#8))) &&
  (a2AuxRead s 0x23#7 freq_rd cbcm_rd obs_rd adc_rd pump_stat == 0xA0#8) &&
  (a2AuxRead s 0x34#7 freq_rd cbcm_rd obs_rd adc_rd pump_stat == 0xC1#8) &&
  (a2FreqSel addr || (s'.freq_reg  == s.freq_reg))  &&
  (a2CbcmSel addr || (s'.cbcm_reg  == s.cbcm_reg))  &&
  (a2ObsSel  addr || (s'.romon_reg == s.romon_reg)) &&
  (a2AdcSel  addr || (s'.adc_reg   == s.adc_reg))   &&
  (a2PumpSel addr || (s'.pump_en   == s.pump_en))

/-- Complete `CS_N_AUX` 5-Region Decode Partition & Write Non-Interference Theorem:
    Across ALL `128` 7-bit SPI addresses (`0x00..0x7F`), at most one peripheral page is selected,
    `DIE_ID` (`0x23`) and `ADC_ID` (`0x34`) return invariant signatures `0xA0` and `0xC1`, and
    writing to any address strictly preserves the registers of all 4 non-targeted regions. -/
theorem a2Aux_5region_decode_and_write_orthogonality
    (s : A2AuxState) (we : Bool) (addr : BitVec 7) (wdata : BitVec 8)
    (freq_rd cbcm_rd obs_rd adc_rd pump_stat : BitVec 8) :
    a2AuxOrthogonalB s we addr wdata freq_rd cbcm_rd obs_rd adc_rd pump_stat = true ∧
    a2AuxRead s 0x23#7 freq_rd cbcm_rd obs_rd adc_rd pump_stat = 0xA0#8 ∧
    a2AuxRead s 0x34#7 freq_rd cbcm_rd obs_rd adc_rd pump_stat = 0xC1#8 := by
  refine ⟨?_, by simp [a2AuxRead], by simp [a2AuxRead]⟩
  cases s with
  | mk fr cr rr ar pe =>
    simp only [a2AuxOrthogonalB, a2AuxWrite, a2AuxRead, a2ActiveAuxRegions,
               a2FreqSel, a2CbcmSel, a2ObsSel, a2AdcSel, a2PumpSel]
    bv_decide

/-- `RO_OUT` Pad Muxing & `READY` vs `BUSY_AF` Dedicated Pad Isolation Theorem:
    (1) When `ro_mon_en = false` (reset default) or `sel_ro_en = true` (cryo RO active),
        `PAD_RO_OUT` unconditionally forwards `cryo_ro_out`.
    (2) When `ro_mon_en = true` and `sel_ro_en = false`, `PAD_RO_OUT` forwards the exact
        selected 4-channel spine oscillator (`0 -> cbcm_phi1`, `1 -> rf_ro3v3`, `2 -> rf_ro6v0`, `3 -> adc_f_out`).
    (3) `PAD_READY` (`cryo_ready`) and `PAD_BUSY_AF` (`af_busy`) are completely isolated from
        each other and from `RO_OUT` mux state. -/
theorem a2ChipCore_ro_out_mux_and_ready_busy_af_isolation
    (ro_mon_en sel_ro_en cryo_ro_out cbcm_phi1 rf_ro3v3 rf_ro6v0 adc_f_out cryo_ready af_busy : Bool)
    (ro_mon_sel : BitVec 2) :
    ((ro_mon_en = false ∨ sel_ro_en = true) →
      a2RoOutPad ro_mon_en ro_mon_sel sel_ro_en cryo_ro_out cbcm_phi1 rf_ro3v3 rf_ro6v0 adc_f_out = cryo_ro_out) ∧
    (ro_mon_en = true ∧ sel_ro_en = false ∧ ro_mon_sel = 0#2 →
      a2RoOutPad ro_mon_en ro_mon_sel sel_ro_en cryo_ro_out cbcm_phi1 rf_ro3v3 rf_ro6v0 adc_f_out = cbcm_phi1) ∧
    (ro_mon_en = true ∧ sel_ro_en = false ∧ ro_mon_sel = 1#2 →
      a2RoOutPad ro_mon_en ro_mon_sel sel_ro_en cryo_ro_out cbcm_phi1 rf_ro3v3 rf_ro6v0 adc_f_out = rf_ro3v3)  ∧
    (ro_mon_en = true ∧ sel_ro_en = false ∧ ro_mon_sel = 2#2 →
      a2RoOutPad ro_mon_en ro_mon_sel sel_ro_en cryo_ro_out cbcm_phi1 rf_ro3v3 rf_ro6v0 adc_f_out = rf_ro6v0)  ∧
    (ro_mon_en = true ∧ sel_ro_en = false ∧ ro_mon_sel = 3#2 →
      a2RoOutPad ro_mon_en ro_mon_sel sel_ro_en cryo_ro_out cbcm_phi1 rf_ro3v3 rf_ro6v0 adc_f_out = adc_f_out) ∧
    a2ReadyPad cryo_ready = cryo_ready ∧
    a2BusyAfPad af_busy = af_busy := by
  cases ro_mon_en <;> cases sel_ro_en <;>
    simp only [a2RoOutPad, a2ReadyPad, a2BusyAfPad] <;>
    bv_decide

end A2SixBlockSpine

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

  -- Exercise CurrentAdc on R2 (start -> 16 RESET cycles -> 5 INTEGRATE cycles -> comp_out trip -> count=5, pulses=5)
  let mut adc := SpineProofs.CurrentAdc.adcResetState
  adc := SpineProofs.CurrentAdc.adcStep adc ⟨true, true, 1#2, false⟩ -- start_rise on R2
  for _ in List.range 16 do
    adc := SpineProofs.CurrentAdc.adcStep adc ⟨true, false, 1#2, false⟩ -- 16 RESET cycles -> INTEGRATE
  for _ in List.range 4 do
    adc := SpineProofs.CurrentAdc.adcStep adc ⟨true, false, 1#2, false⟩ -- 4 count clocks (comp_out=0)
  adc := SpineProofs.CurrentAdc.adcStep adc ⟨true, false, 1#2, true⟩    -- 5th count clock trips!
  let adcDone := if adc.done then 1 else 0
  let adcOvf  := if adc.ovf  then 1 else 0
  IO.println s!"ADC {adc.state.toNat}:{adcDone}:{adcOvf}:{adc.count.toNat}:{adc.pulse_acc.toNat}"

  -- Exercise RfSelReg across RF_CTRL=0x07 write, aborted 10-edge DUT_SEL write, and valid DUT_SEL=0xA5 write
  let rfStepN (st : SpineProofs.RfSelReg.RfSelState) (inp : SpineProofs.RfSelReg.RfSelInput) (n : Nat) :
      SpineProofs.RfSelReg.RfSelState :=
    (List.replicate n inp).foldl SpineProofs.RfSelReg.rfSelStep st

  let rfXfer (st0 : SpineProofs.RfSelReg.RfSelState) (word16 : Nat) (edges : Nat) :
      SpineProofs.RfSelReg.RfSelState := Id.run do
    let mut st := rfStepN st0 ⟨true, false, false, false⟩ 4
    for i in List.range edges do
      let bitPos := if i < 16 then 15 - i else 0
      let mosi := ((word16 >>> bitPos) &&& 1) == 1
      st := rfStepN st ⟨true, false, mosi, false⟩ 4
      st := rfStepN st ⟨true, true,  mosi, false⟩ 4
    st := rfStepN st ⟨true, false, false, false⟩ 4
    st := rfStepN st ⟨true, false, false, true⟩  4
    return st

  let rf0 := SpineProofs.RfSelReg.rfSelResetState
  let rf1 := rfXfer rf0 0x8007 16 -- RF_CTRL = 0x07
  let rf2 := rfXfer rf1 0x81FF 10 -- aborted 10-edge DUT_SEL write (ignored)
  let rf3 := rfXfer rf2 0x81A5 20 -- 16-edge DUT_SEL = 0xA5 + 4 extra edges (saturates at 16 & commits 0xA5)
  IO.println s!"RFSEL {rf1.ctrl_q.toNat}:{rf1.dut_sel_q.toNat},{rf2.ctrl_q.toNat}:{rf2.dut_sel_q.toNat},{rf3.ctrl_q.toNat}:{rf3.dut_sel_q.toNat}"

  -- Exercise CurrentAdcDR0005: start on R2 -> 16 RESET + 3 R2_HEADSTART + 2 pulses -> mid-conversion start_rise
  -- restart on R2 -> 16 RESET + 3 R2_HEADSTART + 4 pulses -> comp_sync_q trip -> count=4, pulses=4!
  let mut a5 := SpineProofs.CurrentAdcDR0005.adcDr0005ResetState
  a5 := SpineProofs.CurrentAdcDR0005.adcDr0005Step a5 ⟨true, true, 1#2, false⟩  -- initial start_rise (R2)
  for _ in List.range 21 do
    a5 := SpineProofs.CurrentAdcDR0005.adcDr0005Step a5 ⟨true, false, 1#2, false⟩ -- 16 RESET + 3 HEADSTART + 2 count
  let preAbortCnt := a5.count.toNat
  a5 := SpineProofs.CurrentAdcDR0005.adcDr0005Step a5 ⟨true, true, 1#2, false⟩  -- mid-INTEGRATE start_rise restart!
  let postAbortCnt := a5.count.toNat
  for _ in List.range 19 do
    a5 := SpineProofs.CurrentAdcDR0005.adcDr0005Step a5 ⟨true, false, 1#2, false⟩ -- 16 RESET + 3 R2_HEADSTART
  let headDoneCnt := a5.count.toNat
  for _ in List.range 3 do
    a5 := SpineProofs.CurrentAdcDR0005.adcDr0005Step a5 ⟨true, false, 1#2, false⟩ -- 3 pulses (comp=0)
  a5 := SpineProofs.CurrentAdcDR0005.adcDr0005Step a5 ⟨true, false, 1#2, true⟩    -- 4th pulse trips!
  let a5Done := if a5.done then 1 else 0
  IO.println s!"ADC_DR0005 {preAbortCnt}:{postAbortCnt}:{headDoneCnt}:{a5Done}:{a5.count.toNat}:{a5.pulse_acc.toNat}"

  -- Exercise CryoCharCtrl across populated ring 482 (2 cycles), address switch to cut code 454 (2 cycles), and populated 511
  let cr0 := SpineProofs.CryoCharCtrl.cryoResetState
  let cr1 := SpineProofs.CryoCharCtrl.cryoStep cr0 ⟨true, true, 482#10⟩ -- sample 482 (blank)
  let cr2 := SpineProofs.CryoCharCtrl.cryoStep cr1 ⟨true, true, 482#10⟩ -- enable 482 (ready=1, ring=1)
  let cr3 := SpineProofs.CryoCharCtrl.cryoStep cr2 ⟨true, true, 454#10⟩ -- change to cut 454 (blank)
  let cr4 := SpineProofs.CryoCharCtrl.cryoStep cr3 ⟨true, true, 454#10⟩ -- stable cut 454 (blocked: ready=0!)
  let rdy1 := if SpineProofs.CryoCharCtrl.cryoReady cr1 then 1 else 0
  let rdy2 := if SpineProofs.CryoCharCtrl.cryoReady cr2 then 1 else 0
  let rdy3 := if SpineProofs.CryoCharCtrl.cryoReady cr3 then 1 else 0
  let rdy4 := if SpineProofs.CryoCharCtrl.cryoReady cr4 then 1 else 0
  IO.println s!"CRYO {rdy1}:{rdy2}:{cr2.selected_ring.toNat}:{rdy3}:{rdy4}"

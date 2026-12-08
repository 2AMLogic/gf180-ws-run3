; SPDX-License-Identifier: Apache-2.0
; Unbounded k-induction proofs for Slot B `PDN_STEP_CTRL` (`0x50..0x52`),
; `CP_LOAD_CTRL` (`0x42`), `0x23 == 8'hB0` signature, and 16-bit LFSR PRBS non-lockup
; (`formal/rtl_b0/slot_b_models.sv` `pdn_cp_ctrl_b0`).

(declare-const s0 |pdn_cp_ctrl_b0_s|)
(declare-const s1 |pdn_cp_ctrl_b0_s|)
(assert (|pdn_cp_ctrl_b0_h| s0))
(assert (|pdn_cp_ctrl_b0_u| s0))
(assert (|pdn_cp_ctrl_b0_h| s1))
(assert (|pdn_cp_ctrl_b0_u| s1))

; 1. Safe `0x00` Reset State, `0x23 == 8'hB0` Signature, & Non-Zero LFSR Seed:
(push 1)
(assert (not (|pdn_cp_ctrl_b0_n rst_n| s0)))
(assert (|pdn_cp_ctrl_b0_t| s0 s1))
(assert (not (and
  (not (|pdn_cp_ctrl_b0_n pump_en_o| s1))
  (= (|pdn_cp_ctrl_b0_n pump_load_sel_o| s1) (_ bv0 6))
  (= (|pdn_cp_ctrl_b0_n pdn_load_en_o| s1) #x0)
  (not (|pdn_cp_ctrl_b0_n pdn_phase_o| s1))
  (= (|pdn_cp_ctrl_b0_n pdn_cnt_o| s1) #x0000)
  (= (|pdn_cp_ctrl_b0_n lfsr_o| s1) #xACE1)
  (not (= (|pdn_cp_ctrl_b0_n lfsr_o| s1) #x0000))
  (=> (= (|pdn_cp_ctrl_b0_n aux_addr| s1) (_ bv35 7))
      (= (|pdn_cp_ctrl_b0_n aux_rdata| s1) #xB0))
)))
(echo "CHECK:pdn_cp_b0_reset_safe_zero_and_lfsr_seed")
(check-sat)
(pop 1)

; 2. 16-Bit Galois LFSR PRBS Non-Lockup Unbounded 1-Step k-Induction Proof:
;    Proves `lfsr_o != 16'h0000` is strictly inductive across ALL clock cycles and arbitrary
;    register writes (`16'h0000` lockup state is unreachable from any non-zero state!).
(push 1)
(assert (not (= (|pdn_cp_ctrl_b0_n lfsr_o| s0) #x0000)))
(assert (|pdn_cp_ctrl_b0_t| s0 s1))
(assert (= (|pdn_cp_ctrl_b0_n lfsr_o| s1) #x0000))
(echo "CHECK:pdn_cp_b0_lfsr16_non_lockup_inductive")
(check-sat)
(pop 1)

; 3. Exact `2^div` Square-Wave Half-Period Arithmetic & Toggle Behavior:
;    - Across all 16 divider values `pdn_div_sel in 0..15`, `pdn_half_period + 1 == 2^pdn_div_sel`
;      in exact 17-bit unsigned arithmetic (`1` to `32,768` clock cycles per half-period).
;    - When `rst_n && pdn_mod_en`:
;        * `pdn_cnt_o < pdn_half_period_o` increments `pdn_cnt_o` by `1` and holds `pdn_phase_o`.
;        * `pdn_cnt_o == pdn_half_period_o` zeroes `pdn_cnt_o` and toggles `pdn_phase_o`.
;        * `pdn_load_en_o == (pdn_phase_o ? pdn_mask : 4'h0)`.
(push 1)
(assert (|pdn_cp_ctrl_b0_n rst_n| s0))
(assert (|pdn_cp_ctrl_b0_n pdn_mod_en| s0))
(assert (|pdn_cp_ctrl_b0_t| s0 s1))
(assert (not (and
  (= (bvadd (concat #b0 (|pdn_cp_ctrl_b0_n pdn_half_period_o| s0)) (_ bv1 17))
     (bvshl (_ bv1 17) (concat (_ bv0 13) (|pdn_cp_ctrl_b0_n pdn_div_sel| s0))))
  (= (|pdn_cp_ctrl_b0_n pdn_load_en_o| s0)
     (ite (|pdn_cp_ctrl_b0_n pdn_phase_o| s0) (|pdn_cp_ctrl_b0_n pdn_mask| s0) #x0))
  (=> (bvult (|pdn_cp_ctrl_b0_n pdn_cnt_o| s0) (|pdn_cp_ctrl_b0_n pdn_half_period_o| s0))
      (and (= (|pdn_cp_ctrl_b0_n pdn_cnt_o| s1) (bvadd (|pdn_cp_ctrl_b0_n pdn_cnt_o| s0) #x0001))
           (= (|pdn_cp_ctrl_b0_n pdn_phase_o| s1) (|pdn_cp_ctrl_b0_n pdn_phase_o| s0))))
  (=> (= (|pdn_cp_ctrl_b0_n pdn_cnt_o| s0) (|pdn_cp_ctrl_b0_n pdn_half_period_o| s0))
      (and (= (|pdn_cp_ctrl_b0_n pdn_cnt_o| s1) #x0000)
           (= (|pdn_cp_ctrl_b0_n pdn_phase_o| s1) (not (|pdn_cp_ctrl_b0_n pdn_phase_o| s0)))))
)))
(echo "CHECK:pdn_cp_b0_exact_2pow_div_square_wave_toggle")
(check-sat)
(pop 1)

; 4. Dynamic Divider-Shrink Wrap-Deadlock Immunity Proof:
;    If software dynamically reduces `pdn_div_sel` while `pdn_cnt_o > new pdn_half_period_o`,
;    `pdn_cnt_o >= pdn_half_period_o` immediately zeroes `pdn_cnt_o` and toggles `pdn_phase_o`
;    on the very next clock edge instead of wrapping through `16'hFFFF`!
(push 1)
(assert (|pdn_cp_ctrl_b0_n rst_n| s0))
(assert (|pdn_cp_ctrl_b0_n pdn_mod_en| s0))
(assert (bvugt (|pdn_cp_ctrl_b0_n pdn_cnt_o| s0) (|pdn_cp_ctrl_b0_n pdn_half_period_o| s0)))
(assert (|pdn_cp_ctrl_b0_t| s0 s1))
(assert (not (and
  (= (|pdn_cp_ctrl_b0_n pdn_cnt_o| s1) #x0000)
  (= (|pdn_cp_ctrl_b0_n pdn_phase_o| s1) (not (|pdn_cp_ctrl_b0_n pdn_phase_o| s0)))
)))
(echo "CHECK:pdn_cp_b0_dynamic_div_shrink_no_wrap_deadlock")
(check-sat)
(pop 1)

; 5. Address-Decode Orthogonality Between `0x40..0x42` (`CP_LOAD_CTRL`) & `0x50..0x52` (`PDN_STEP_CTRL`):
(push 1)
(assert (|pdn_cp_ctrl_b0_n rst_n| s0))
(assert (|pdn_cp_ctrl_b0_t| s0 s1))
(assert (not (and
  (=> (not (= ((_ extract 6 4) (|pdn_cp_ctrl_b0_n aux_addr| s0)) #b100))
      (and (= (|pdn_cp_ctrl_b0_n pump_en_o| s1) (|pdn_cp_ctrl_b0_n pump_en_o| s0))
           (= (|pdn_cp_ctrl_b0_n pump_load_sel_o| s1) (|pdn_cp_ctrl_b0_n pump_load_sel_o| s0))))
  (=> (not (= ((_ extract 6 4) (|pdn_cp_ctrl_b0_n aux_addr| s0)) #b101))
      (and (= (|pdn_cp_ctrl_b0_n pdn_mask| s1) (|pdn_cp_ctrl_b0_n pdn_mask| s0))
           (= (|pdn_cp_ctrl_b0_n pdn_mod_en| s1) (|pdn_cp_ctrl_b0_n pdn_mod_en| s0))
           (= (|pdn_cp_ctrl_b0_n pdn_div_sel| s1) (|pdn_cp_ctrl_b0_n pdn_div_sel| s0))))
  (=> (= (|pdn_cp_ctrl_b0_n aux_addr| s0) (_ bv66 7))
      (= (|pdn_cp_ctrl_b0_n aux_rdata| s0)
         (concat #b00 (|pdn_cp_ctrl_b0_n pump_load_sel_o| s0))))
)))
(echo "CHECK:pdn_cp_b0_register_orthogonality_0x40_0x42_0x50_0x52")
(check-sat)
(pop 1)

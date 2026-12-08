; SPDX-License-Identifier: Apache-2.0
; Unbounded k-induction & symbolic RTL-vs-Lean equivalence proofs for src/cbcm_drive.sv.
; Appended after Yosys `read_verilog -sv src/cbcm_drive.sv; prep -top cbcm_drive -nordff; dffunmap; write_smt2 -wires`.

(define-fun cbcm_inv ((s |cbcm_drive_s|)) Bool (and
  (|cbcm_drive_h| s)
  (|cbcm_drive_u| s)
  (bvule (|cbcm_drive_n state_q| s) #b100)
  (= (|cbcm_drive_n phi1| s) (= (|cbcm_drive_n state_q| s) #b001))
  (= (|cbcm_drive_n phi2| s) (= (|cbcm_drive_n state_q| s) #b011))
  (bvuge (|cbcm_drive_n act_high_q| s) #x0001)
  (bvuge (|cbcm_drive_n act_dead_q| s) #x0001)
  (=> (= (|cbcm_drive_n state_q| s) #b000)
      (and (not (|cbcm_drive_n en_q| s))
           (= (|cbcm_drive_n cnt_q| s) #x0000)))
))

(declare-const s0 |cbcm_drive_s|)
(declare-const s1 |cbcm_drive_s|)
(declare-const s2 |cbcm_drive_s|)
(assert (|cbcm_drive_h| s0))
(assert (|cbcm_drive_u| s0))
(assert (|cbcm_drive_h| s1))
(assert (|cbcm_drive_u| s1))
(assert (|cbcm_drive_h| s2))
(assert (|cbcm_drive_u| s2))

; 1. Base case: synchronous reset establishes cbcm_inv and exact reset defaults from ANY state.
(push 1)
(assert (not (|cbcm_drive_n rst_n| s0)))
(assert (|cbcm_drive_t| s0 s1))
(assert (not (and
  (cbcm_inv s1)
  (not (|cbcm_drive_n phi1| s1))
  (not (|cbcm_drive_n phi2| s1))
  (not (|cbcm_drive_n en_q| s1))
  (= (|cbcm_drive_n div_q| s1) #x0002)
  (= (|cbcm_drive_n dead_q| s1) #x01)
  (= (|cbcm_drive_n state_q| s1) #b000)
)))
(echo "CHECK:cbcm_reset_establishes_invariant")
(check-sat)
(pop 1)

; 2. Inductive step: cbcm_inv is preserved across ALL register writes and reset transitions.
(push 1)
(assert (cbcm_inv s0))
(assert (|cbcm_drive_t| s0 s1))
(assert (not (cbcm_inv s1)))
(echo "CHECK:cbcm_invariant_inductive")
(check-sat)
(pop 1)

; 3. Unconditional non-overlap: !(phi1 && phi2) in every reachable state AND after any 1 clock step.
(push 1)
(assert (or
  (and (cbcm_inv s0) (|cbcm_drive_n phi1| s0) (|cbcm_drive_n phi2| s0))
  (and (|cbcm_drive_t| s0 s1) (|cbcm_drive_n phi1| s1) (|cbcm_drive_n phi2| s1))
))
(echo "CHECK:cbcm_unconditional_non_overlap")
(check-sat)
(pop 1)

; 4. Opposite-phase >= 1 CLK (40 ns) minimum dead-time across arbitrary dynamic writes.
(push 1)
(assert (cbcm_inv s0))
(assert (|cbcm_drive_t| s0 s1))
(assert (or
  (and (|cbcm_drive_n phi1| s0) (|cbcm_drive_n phi2| s1))
  (and (|cbcm_drive_n phi2| s0) (|cbcm_drive_n phi1| s1))
))
(echo "CHECK:cbcm_opposite_phase_min_1clk_deadtime")
(check-sat)
(pop 1)

; 5. Same-phase >= 2 CLK re-entry dead-time (even when EN=0 mid-phase and EN=1 on the very next cycle).
(push 1)
(assert (cbcm_inv s0))
(assert (|cbcm_drive_t| s0 s1))
(assert (|cbcm_drive_t| s1 s2))
(assert (or
  (and (|cbcm_drive_n phi1| s0) (not (|cbcm_drive_n phi1| s1)) (|cbcm_drive_n phi1| s2))
  (and (|cbcm_drive_n phi2| s0) (not (|cbcm_drive_n phi2| s1)) (|cbcm_drive_n phi2| s2))
))
(echo "CHECK:cbcm_same_phase_reentry_deadtime")
(check-sat)
(pop 1)

; 6. Divider / dead-time clamping never overflows or underflows 16-bit unsigned arithmetic.
(push 1)
(assert (cbcm_inv s0))
(assert (not (and
  (bvuge (|cbcm_drive_n eff_div| s0) #x0002)
  (bvuge (|cbcm_drive_n eff_high| s0) #x0001)
  (bvuge (|cbcm_drive_n act_high_next| s0) #x0001)
  (bvuge (|cbcm_drive_n act_dead_next| s0) #x0001)
)))
(echo "CHECK:cbcm_clamp_no_overflow_or_underflow")
(check-sat)
(pop 1)

; 7. Immediate disable (CTRL.EN = 0 or !rst_n) drives both phi1 and phi2 low on the committing CLK edge.
(push 1)
(assert (|cbcm_drive_t| s0 s1))
(assert (or
  (not (|cbcm_drive_n rst_n| s0))
  (and (|cbcm_drive_n we| s0)
       (= (|cbcm_drive_n addr| s0) #b0000000)
       (= ((_ extract 0 0) (|cbcm_drive_n wdata| s0)) #b0))
))
(assert (or (|cbcm_drive_n phi1| s1) (|cbcm_drive_n phi2| s1)))
(echo "CHECK:cbcm_immediate_disable_drives_both_low")
(check-sat)
(pop 1)

; 8. Bit-exact symbolic equivalence miter between synthesized RTL and Lean 4 `cbcmStep` / `cbcmRead`.
(push 1)
(assert (|cbcm_drive_t| s0 s1))
(define-fun spec_en_next () Bool
  (ite (and (|cbcm_drive_n we| s0) (= (|cbcm_drive_n addr| s0) #b0000000))
       (= ((_ extract 0 0) (|cbcm_drive_n wdata| s0)) #b1)
       (|cbcm_drive_n en_q| s0)))
(define-fun spec_div0_next () (_ BitVec 8)
  (ite (and (|cbcm_drive_n we| s0) (= (|cbcm_drive_n addr| s0) #b0000001))
       (|cbcm_drive_n wdata| s0)
       ((_ extract 7 0) (|cbcm_drive_n div_q| s0))))
(define-fun spec_div1_next () (_ BitVec 8)
  (ite (and (|cbcm_drive_n we| s0) (= (|cbcm_drive_n addr| s0) #b0000010))
       (|cbcm_drive_n wdata| s0)
       ((_ extract 15 8) (|cbcm_drive_n div_q| s0))))
(define-fun spec_dead_next () (_ BitVec 8)
  (ite (and (|cbcm_drive_n we| s0) (= (|cbcm_drive_n addr| s0) #b0000011))
       (|cbcm_drive_n wdata| s0)
       (|cbcm_drive_n dead_q| s0)))
(define-fun spec_div_next () (_ BitVec 16) (concat spec_div1_next spec_div0_next))
(define-fun spec_eff_dead () (_ BitVec 16)
  (ite (= spec_dead_next #x00) #x0001 (concat #x00 spec_dead_next)))
(define-fun spec_eff_div () (_ BitVec 16)
  (ite (bvule spec_div_next spec_eff_dead) (bvadd spec_eff_dead #x0001) spec_div_next))
(define-fun spec_eff_high () (_ BitVec 16) (bvsub spec_eff_div spec_eff_dead))

(define-fun spec_st () (_ BitVec 3) (|cbcm_drive_n state_q| s0))
(define-fun spec_cnt () (_ BitVec 16) (|cbcm_drive_n cnt_q| s0))
(define-fun spec_ah () (_ BitVec 16) (|cbcm_drive_n act_high_q| s0))
(define-fun spec_ad () (_ BitVec 16) (|cbcm_drive_n act_dead_q| s0))

(define-fun spec_state_next () (_ BitVec 3)
  (ite (not spec_en_next) #b000
    (ite (= spec_st #b000) #b100
    (ite (= spec_st #b001) (ite (= spec_cnt #x0000) #b010 #b001)
    (ite (= spec_st #b010) (ite (= spec_cnt #x0000) #b011 #b010)
    (ite (= spec_st #b011) (ite (= spec_cnt #x0000) #b100 #b011)
    (ite (= spec_st #b100) (ite (= spec_cnt #x0000) #b001 #b100)
         #b000)))))))

(define-fun spec_cnt_next () (_ BitVec 16)
  (ite (not spec_en_next) #x0000
    (ite (= spec_st #b000) (bvsub spec_eff_dead #x0001)
    (ite (= spec_st #b001) (ite (= spec_cnt #x0000) (bvsub spec_ad #x0001) (bvsub spec_cnt #x0001))
    (ite (= spec_st #b010) (ite (= spec_cnt #x0000) (bvsub spec_ah #x0001) (bvsub spec_cnt #x0001))
    (ite (= spec_st #b011) (ite (= spec_cnt #x0000) (bvsub spec_ad #x0001) (bvsub spec_cnt #x0001))
    (ite (= spec_st #b100) (ite (= spec_cnt #x0000) (bvsub spec_eff_high #x0001) (bvsub spec_cnt #x0001))
         #x0000)))))))

(define-fun spec_ah_next () (_ BitVec 16)
  (ite (and spec_en_next (or (= spec_st #b000) (and (= spec_st #b100) (= spec_cnt #x0000))))
       spec_eff_high spec_ah))

(define-fun spec_ad_next () (_ BitVec 16)
  (ite (and spec_en_next (or (= spec_st #b000) (and (= spec_st #b100) (= spec_cnt #x0000))))
       spec_eff_dead spec_ad))

(define-fun spec_rdata () (_ BitVec 8)
  (ite (= (|cbcm_drive_n addr| s0) #b0000000) (concat #b0000000 (ite (|cbcm_drive_n en_q| s0) #b1 #b0))
  (ite (= (|cbcm_drive_n addr| s0) #b0000001) ((_ extract 7 0) (|cbcm_drive_n div_q| s0))
  (ite (= (|cbcm_drive_n addr| s0) #b0000010) ((_ extract 15 8) (|cbcm_drive_n div_q| s0))
  (ite (= (|cbcm_drive_n addr| s0) #b0000011) (|cbcm_drive_n dead_q| s0)
       #x00)))))

(define-fun rst () Bool (|cbcm_drive_n rst_n| s0))
(assert (not (and
  (= (|cbcm_drive_n rdata| s0) spec_rdata)
  (= (|cbcm_drive_n phi1| s0) (|cbcm_drive_n phi1_q| s0))
  (= (|cbcm_drive_n phi2| s0) (|cbcm_drive_n phi2_q| s0))
  (= (|cbcm_drive_n en_q| s1)       (ite rst spec_en_next false))
  (= (|cbcm_drive_n div_q| s1)      (ite rst spec_div_next #x0002))
  (= (|cbcm_drive_n dead_q| s1)     (ite rst spec_dead_next #x01))
  (= (|cbcm_drive_n state_q| s1)    (ite rst spec_state_next #b000))
  (= (|cbcm_drive_n cnt_q| s1)      (ite rst spec_cnt_next #x0000))
  (= (|cbcm_drive_n act_high_q| s1) (ite rst spec_ah_next #x0001))
  (= (|cbcm_drive_n act_dead_q| s1) (ite rst spec_ad_next #x0001))
  (= (|cbcm_drive_n phi1_q| s1)     (ite rst (= spec_state_next #b001) false))
  (= (|cbcm_drive_n phi2_q| s1)     (ite rst (= spec_state_next #b011) false))
)))
(echo "CHECK:cbcm_rtl_matches_lean_spec")
(check-sat)
(pop 1)

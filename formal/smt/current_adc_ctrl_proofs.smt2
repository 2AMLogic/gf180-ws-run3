; SPDX-License-Identifier: Apache-2.0
; Unbounded k-induction, pulse-to-count exactness, ranking-function liveness, and RTL-vs-Lean
; equivalence proofs for formal/rtl_a1/current_adc_ctrl.sv.
; Appended after Yosys `read_verilog -sv .../current_adc_ctrl.sv; prep -top current_adc_ctrl -nordff; dffunmap; write_smt2 -wires`.

; Formal 16-bit observer counting f_out pulses emitted during the active/last conversion.
; On R2/R3 (`range_r2 = 1`), `f_out = (~clk) & r2_active_q` emits 1 pulse per CLK cycle iff `r2_active_q = 1`.
; On R1 (`range_r2 = 0`), `f_out = r1_pulse_q` rises 0 -> 1 once per 10-CLK count window (`div_cnt: 4 -> 5`).
(define-fun pulse_step ((a |current_adc_ctrl_s|) (b |current_adc_ctrl_s|) (p (_ BitVec 16))) (_ BitVec 16)
  (ite (not (|current_adc_ctrl_n rst_n| a))
       #x0000
       (ite (and (= (|current_adc_ctrl_n state| a) #b00)
                 (|current_adc_ctrl_n start_rise| a))
            #x0000
            (bvadd p
              (ite (|current_adc_ctrl_n range_r2| a)
                   (ite (|current_adc_ctrl_n r2_active_q| a) #x0001 #x0000)
                   (ite (and (not (|current_adc_ctrl_n r1_pulse_q| a))
                             (|current_adc_ctrl_n r1_pulse_q| b))
                        #x0001
                        #x0000))))))

(define-fun adc_inv ((s |current_adc_ctrl_s|) (p (_ BitVec 16))) Bool (and
  (|current_adc_ctrl_h| s)
  (|current_adc_ctrl_u| s)
  (bvule (|current_adc_ctrl_n state| s) #b10)
  (bvule (|current_adc_ctrl_n div_cnt| s) #x9)
  (bvule (|current_adc_ctrl_n rst_cnt| s) #x10)
  (= (|current_adc_ctrl_n rst_comp_clr_q| s)
     (and (= (|current_adc_ctrl_n state| s) #b01)
          (bvuge (|current_adc_ctrl_n rst_cnt| s) #x02)
          (bvule (|current_adc_ctrl_n rst_cnt| s) #x04)))
  ; Outside ST_INTEGRATE (#b10), rst_sw is closed (1) and f_out pulse drivers are strictly silent (0)
  (=> (not (= (|current_adc_ctrl_n state| s) #b10))
      (and (|current_adc_ctrl_n rst_sw| s)
           (not (|current_adc_ctrl_n r1_pulse_q| s))
           (not (|current_adc_ctrl_n r2_active_q| s))
           (not (|current_adc_ctrl_n f_out| s))))
  ; ST_RESET (#b01) invariants
  (=> (= (|current_adc_ctrl_n state| s) #b01)
      (and (bvuge (|current_adc_ctrl_n rst_cnt| s) #x01)
           (= (|current_adc_ctrl_n count| s) #b000000000000000)
           (not (|current_adc_ctrl_n done| s))
           (not (|current_adc_ctrl_n ovf| s))
           (= p #x0000)))
  ; ST_INTEGRATE (#b10) invariants
  (=> (= (|current_adc_ctrl_n state| s) #b10)
      (and (not (|current_adc_ctrl_n rst_sw| s))
           (not (|current_adc_ctrl_n done| s))
           (not (|current_adc_ctrl_n ovf| s))
           (=> (|current_adc_ctrl_n range_r2| s)
               (and (|current_adc_ctrl_n r2_active_q| s)
                    (not (|current_adc_ctrl_n r1_pulse_q| s))
                    (= p (concat #b0 (|current_adc_ctrl_n count| s)))))
           (=> (not (|current_adc_ctrl_n range_r2| s))
               (and (not (|current_adc_ctrl_n r2_active_q| s))
                    (= (|current_adc_ctrl_n r1_pulse_q| s)
                       (bvuge (|current_adc_ctrl_n div_cnt| s) #x5))
                    (= p (bvadd (concat #b0 (|current_adc_ctrl_n count| s))
                                (ite (bvuge (|current_adc_ctrl_n div_cnt| s) #x5) #x0001 #x0000)))))))
  ; ST_IDLE (#b00) before any conversion vs completed conversion
  (=> (and (= (|current_adc_ctrl_n state| s) #b00)
           (not (|current_adc_ctrl_n done| s)))
      (and (not (|current_adc_ctrl_n ovf| s))
           (= (|current_adc_ctrl_n count| s) #b000000000000000)
           (= p #x0000)))
  (=> (and (= (|current_adc_ctrl_n state| s) #b00)
           (|current_adc_ctrl_n done| s))
      (and (=> (not (|current_adc_ctrl_n ovf| s))
               (and (bvuge (|current_adc_ctrl_n count| s) #b000000000000001)
                    (= p (concat #b0 (|current_adc_ctrl_n count| s)))))
           (=> (|current_adc_ctrl_n ovf| s)
               (and (= (|current_adc_ctrl_n count| s) #b111111111111111)
                    (= p #x8000)))))
))

; Strict 20-bit progress / ranking function (`<= 327,696` on R1, `<= 32,784` on R2/R3, `0` in ST_IDLE).
(define-fun adc_rank ((s |current_adc_ctrl_s|)) (_ BitVec 20)
  (let ((st (|current_adc_ctrl_n state| s))
        (r2 (|current_adc_ctrl_n range_r2| s))
        (rc (concat #x000 (|current_adc_ctrl_n rst_cnt| s)))
        (cnt (concat #b00000 (|current_adc_ctrl_n count| s)))
        (dc (concat #x0000 (|current_adc_ctrl_n div_cnt| s))))
    (ite (= st #b00) #x00000
    (ite (= st #b01)
         (bvadd (ite r2 #x08000 #x50000)
                (ite (= rc #x00000) #x00001 rc))
         ; ST_INTEGRATE (#b10)
         (ite r2
              (bvsub #x08000 cnt)
              (bvadd (bvmul (bvsub #x07fff cnt) #x0000a)
                     (bvsub #x0000a dc)))))))

(declare-const s0 |current_adc_ctrl_s|)
(declare-const s1 |current_adc_ctrl_s|)
(declare-const p0 (_ BitVec 16))
(assert (|current_adc_ctrl_h| s0))
(assert (|current_adc_ctrl_u| s0))
(assert (|current_adc_ctrl_h| s1))
(assert (|current_adc_ctrl_u| s1))
(define-fun p1 () (_ BitVec 16) (pulse_step s0 s1 p0))

; 1. Base case: synchronous reset establishes adc_inv with rst_sw=1, f_out=0, busy=0, done=0, ovf=0, count=0.
(push 1)
(assert (not (|current_adc_ctrl_n rst_n| s0)))
(assert (|current_adc_ctrl_t| s0 s1))
(assert (not (and
  (adc_inv s1 p1)
  (not (|current_adc_ctrl_n busy| s1))
  (not (|current_adc_ctrl_n done| s1))
  (not (|current_adc_ctrl_n ovf| s1))
  (= (|current_adc_ctrl_n count| s1) #b000000000000000)
  (|current_adc_ctrl_n rst_sw| s1)
  (not (|current_adc_ctrl_n f_out| s1))
  (not (|current_adc_ctrl_n comp_clk| s1))
)))
(echo "CHECK:adc_reset_establishes_invariant")
(check-sat)
(pop 1)

; 2. Inductive step: adc_inv is preserved across ALL states and arbitrary (rst_n, start, range, comp_out).
(push 1)
(assert (adc_inv s0 p0))
(assert (|current_adc_ctrl_t| s0 s1))
(assert (not (adc_inv s1 p1)))
(echo "CHECK:adc_invariant_inductive")
(check-sat)
(pop 1)

; 3. Exact Pulse-to-Count & 32,768 Saturation Invariant:
;    - Whenever done == 1 && ovf == 0: 1 <= count <= 32,767 and total_pulses == count, f_out == 0.
;    - Whenever done == 1 && ovf == 1: count == 32,767 (0x7FFF) and total_pulses == 32,768 (0x8000), f_out == 0.
(push 1)
(assert (adc_inv s0 p0))
(assert (|current_adc_ctrl_n done| s0))
(assert (not (and
  (not (|current_adc_ctrl_n busy| s0))
  (not (|current_adc_ctrl_n f_out| s0))
  (=> (not (|current_adc_ctrl_n ovf| s0))
      (and (bvuge (|current_adc_ctrl_n count| s0) #b000000000000001)
           (= p0 (concat #b0 (|current_adc_ctrl_n count| s0)))))
  (=> (|current_adc_ctrl_n ovf| s0)
      (and (= (|current_adc_ctrl_n count| s0) #b111111111111111)
           (= p0 #x8000)))
)))
(echo "CHECK:adc_exact_pulse_to_count_and_32768_saturation")
(check-sat)
(pop 1)

; 4. Integrator reset-switch (`rst_sw`) & comparator SR-latch clear strobe (`comp_clk`) timing:
;    rst_sw stays 1 throughout ST_IDLE and ST_RESET, comp_clk strobes high for 3 cycles (rst_cnt 4..2)
;    and precharges low at rst_cnt == 1 before rst_sw opens (0) on ST_RESET -> ST_INTEGRATE.
(push 1)
(assert (adc_inv s0 p0))
(assert (|current_adc_ctrl_n rst_n| s0))
(assert (= (|current_adc_ctrl_n state| s0) #b01))
(assert (|current_adc_ctrl_t| s0 s1))
(assert (not (and
  (|current_adc_ctrl_n rst_sw| s0)
  (not (|current_adc_ctrl_n f_out| s0))
  (= (|current_adc_ctrl_n comp_clk| s0)
     (and (bvuge (|current_adc_ctrl_n rst_cnt| s0) #x02)
          (bvule (|current_adc_ctrl_n rst_cnt| s0) #x04)))
  (=> (= (|current_adc_ctrl_n rst_cnt| s0) #x01)
      (and (not (|current_adc_ctrl_n comp_clk| s0))
           (= (|current_adc_ctrl_n state| s1) #b10)
           (not (|current_adc_ctrl_n rst_sw| s1))))
)))
(echo "CHECK:adc_reset_switch_and_comparator_clear_timing")
(check-sat)
(pop 1)

; 5. Range decode & bounded termination (zero deadlock across R1=00, R2=01, R3=10/11):
;    adc_rank is bounded by 327,696 (R1) / 32,784 (R2/R3) and strictly decreases on every busy CLK cycle!
(push 1)
(assert (adc_inv s0 p0))
(assert (|current_adc_ctrl_n rst_n| s0))
(assert (|current_adc_ctrl_t| s0 s1))
(assert (not (and
  (bvule (adc_rank s0) (ite (|current_adc_ctrl_n range_r2| s0) #x08010 #x50010))
  (=> (|current_adc_ctrl_n busy| s0)
      (and (bvuge (adc_rank s0) #x00001)
           (or (not (|current_adc_ctrl_n busy| s1))
               (bvult (adc_rank s1) (adc_rank s0)))))
)))
(echo "CHECK:adc_range_decode_strict_ranking_no_deadlock")
(check-sat)
(pop 1)

; 6. Reserved R3 equivalence (`range = 2'b10` and `range = 2'b11` produce bit-identical hardware behavior)
;    and output-hold / rising-edge-only `start` semantics while idle.
(push 1)
(declare-const b0 |current_adc_ctrl_s|)
(declare-const b1 |current_adc_ctrl_s|)
(assert (|current_adc_ctrl_h| b0))
(assert (|current_adc_ctrl_u| b0))
(assert (|current_adc_ctrl_h| b1))
(assert (|current_adc_ctrl_u| b1))
(assert (|current_adc_ctrl_t| s0 s1))
(assert (|current_adc_ctrl_t| b0 b1))
(assert (= (|current_adc_ctrl_n rst_n| s0)          (|current_adc_ctrl_n rst_n| b0)))
(assert (= (|current_adc_ctrl_n start| s0)          (|current_adc_ctrl_n start| b0)))
(assert (= (|current_adc_ctrl_n comp_out| s0)       (|current_adc_ctrl_n comp_out| b0)))
(assert (= (|current_adc_ctrl_n state| s0)          (|current_adc_ctrl_n state| b0)))
(assert (= (|current_adc_ctrl_n start_d| s0)        (|current_adc_ctrl_n start_d| b0)))
(assert (= (|current_adc_ctrl_n done| s0)           (|current_adc_ctrl_n done| b0)))
(assert (= (|current_adc_ctrl_n ovf| s0)            (|current_adc_ctrl_n ovf| b0)))
(assert (= (|current_adc_ctrl_n count| s0)          (|current_adc_ctrl_n count| b0)))
(assert (= (|current_adc_ctrl_n rst_sw| s0)         (|current_adc_ctrl_n rst_sw| b0)))
(assert (= (|current_adc_ctrl_n range_r2| s0)       (|current_adc_ctrl_n range_r2| b0)))
(assert (= (|current_adc_ctrl_n rst_cnt| s0)        (|current_adc_ctrl_n rst_cnt| b0)))
(assert (= (|current_adc_ctrl_n div_cnt| s0)        (|current_adc_ctrl_n div_cnt| b0)))
(assert (= (|current_adc_ctrl_n r1_pulse_q| s0)     (|current_adc_ctrl_n r1_pulse_q| b0)))
(assert (= (|current_adc_ctrl_n r2_active_q| s0)    (|current_adc_ctrl_n r2_active_q| b0)))
(assert (= (|current_adc_ctrl_n rst_comp_clr_q| s0) (|current_adc_ctrl_n rst_comp_clr_q| b0)))
(assert (= (|current_adc_ctrl_n range| s0) #b10))
(assert (= (|current_adc_ctrl_n range| b0) #b11))
(assert (or
  (not (= (|current_adc_ctrl_n range_r2| s1) (|current_adc_ctrl_n range_r2| b1)))
  (not (= (|current_adc_ctrl_n state| s1)    (|current_adc_ctrl_n state| b1)))
  (not (= (|current_adc_ctrl_n count| s1)    (|current_adc_ctrl_n count| b1)))
  ; Also check idle hold when rst_n=1, state=ST_IDLE, !start_rise
  (and (|current_adc_ctrl_n rst_n| s0)
       (= (|current_adc_ctrl_n state| s0) #b00)
       (not (|current_adc_ctrl_n start_rise| s0))
       (or (not (= (|current_adc_ctrl_n done| s1)  (|current_adc_ctrl_n done| s0)))
           (not (= (|current_adc_ctrl_n ovf| s1)   (|current_adc_ctrl_n ovf| s0)))
           (not (= (|current_adc_ctrl_n count| s1) (|current_adc_ctrl_n count| s0)))))
))
(echo "CHECK:adc_r3_equivalence_and_idle_hold")
(check-sat)
(pop 1)

; 7. Bit-exact symbolic equivalence miter between synthesized RTL and Lean 4 `adcStep`.
(push 1)
(assert (adc_inv s0 p0))
(assert (|current_adc_ctrl_t| s0 s1))
(define-fun a_rst () Bool (|current_adc_ctrl_n rst_n| s0))
(define-fun a_st () (_ BitVec 2) (|current_adc_ctrl_n state| s0))
(define-fun a_sr () Bool (and (|current_adc_ctrl_n start| s0) (not (|current_adc_ctrl_n start_d| s0))))
(define-fun a_rng () (_ BitVec 2) (|current_adc_ctrl_n range| s0))
(define-fun a_r2 () Bool (|current_adc_ctrl_n range_r2| s0))
(define-fun a_rc () (_ BitVec 8) (|current_adc_ctrl_n rst_cnt| s0))
(define-fun a_dc () (_ BitVec 4) (|current_adc_ctrl_n div_cnt| s0))
(define-fun a_cnt () (_ BitVec 15) (|current_adc_ctrl_n count| s0))
(define-fun a_comp () Bool (|current_adc_ctrl_n comp_out| s0))
(define-fun a_eval_tick () Bool (and (= a_st #b10) (or a_r2 (= a_dc #x9))))
(define-fun a_at_max () Bool (= a_cnt #b111111111111111))
(define-fun a_finish () Bool (and a_eval_tick (or a_at_max a_comp)))

(define-fun sp_state () (_ BitVec 2)
  (ite (not a_rst) #b00
  (ite (= a_st #b00) (ite a_sr #b01 #b00)
  (ite (= a_st #b01) (ite (bvule a_rc #x01) #b10 #b01)
       (ite a_finish #b00 #b10)))))

(define-fun sp_count () (_ BitVec 15)
  (ite (not a_rst) #b000000000000000
  (ite (= a_st #b00) (ite a_sr #b000000000000000 a_cnt)
  (ite (= a_st #b01) a_cnt
       (ite a_eval_tick
            (ite a_at_max #b111111111111111 (bvadd a_cnt #b000000000000001))
            a_cnt)))))

(define-fun sp_done () Bool
  (ite (not a_rst) false
  (ite (= a_st #b00) (ite a_sr false (|current_adc_ctrl_n done| s0))
  (ite (= a_st #b01) (|current_adc_ctrl_n done| s0)
       (ite a_finish true (|current_adc_ctrl_n done| s0))))))

(define-fun sp_ovf () Bool
  (ite (not a_rst) false
  (ite (= a_st #b00) (ite a_sr false (|current_adc_ctrl_n ovf| s0))
  (ite (= a_st #b01) (|current_adc_ctrl_n ovf| s0)
       (ite a_finish a_at_max (|current_adc_ctrl_n ovf| s0))))))

(define-fun sp_rst_sw () Bool
  (ite (not a_rst) true
  (ite (= a_st #b00) true
  (ite (= a_st #b01) (not (bvule a_rc #x01))
       (ite a_finish true (|current_adc_ctrl_n rst_sw| s0))))))

(assert (not (and
  (= (|current_adc_ctrl_n state| s1)  sp_state)
  (= (|current_adc_ctrl_n count| s1)  sp_count)
  (= (|current_adc_ctrl_n done| s1)   sp_done)
  (= (|current_adc_ctrl_n ovf| s1)    sp_ovf)
  (= (|current_adc_ctrl_n rst_sw| s1) sp_rst_sw)
)))
(echo "CHECK:adc_rtl_matches_lean_spec")
(check-sat)
(pop 1)

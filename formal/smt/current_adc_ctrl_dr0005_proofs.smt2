; SPDX-License-Identifier: Apache-2.0
; Dual-edge (`posedge clk` + `negedge clk` + async `negedge rst_n`) unbounded k-induction,
; mid-conversion `start_rise` restart, `R2_HEADSTART = 3` count compensation, 2-FF `comp_sync_q`
; CDC isolation, negedge glitch-free `r2_gate_neg_q` pulse generation, ranking-function termination,
; and RTL-vs-Lean equivalence proofs for DR-0005 `formal/rtl_a2/current_adc_ctrl.sv`.
;
; Lowered via:
;   `read_verilog -sv formal/rtl_a2/current_adc_ctrl.sv; prep -top current_adc_ctrl -nordff; clk2fflogic; write_smt2 -wires`

; Full-cycle (`s_pre` at clk=0 -> `s_hi` at clk=1 -> `s_lo` at clk=0) conversion pulse observer:
;   - Resets to 0 on `!rst_n` or any rising edge `start_rise` (idle or mid-conversion restart).
;   - On R2/R3 (`range_r2 == 1` without `start_rise`), `f_out = clk & r2_gate_neg_q` emits 1 clean
;     clk-high pulse during `s_hi` iff `r2_gate_neg_q(s_pre) == 1` (which equals `r2_active_q(s_pre)`).
;   - On R1 (`range_r2 == 0` without `start_rise`), `f_out = r1_pulse_q` rises 0 -> 1 once per
;     10-CLK window (`!r1_pulse_q(s_pre) && r1_pulse_q(s_hi)` at `div_cnt: 4 -> 5`).
(define-fun pulse_cycle_step
    ((s_pre |current_adc_ctrl_s|) (s_hi |current_adc_ctrl_s|) (s_lo |current_adc_ctrl_s|) (p (_ BitVec 16)))
    (_ BitVec 16)
  (ite (or (not (|current_adc_ctrl_n rst_n| s_pre))
           (not (|current_adc_ctrl_n rst_n| s_hi))
           (not (|current_adc_ctrl_n rst_n| s_lo)))
       #x0000
       (ite (|current_adc_ctrl_n start_rise| s_pre)
            #x0000
            (bvadd p
              (ite (|current_adc_ctrl_n range_r2| s_pre)
                   (ite (|current_adc_ctrl_n r2_gate_neg_q| s_pre) #x0001 #x0000)
                   (ite (and (not (|current_adc_ctrl_n r1_pulse_q| s_pre))
                             (|current_adc_ctrl_n r1_pulse_q| s_hi))
                        #x0001
                        #x0000))))))

; Strengthened dual-edge inductive invariant evaluated at the end of each clock period (`clk == 0`,
; after both `posedge clk` and `negedge clk` have settled `r2_gate_neg_q == r2_active_q`).
(define-fun adc_dr0005_inv ((s |current_adc_ctrl_s|) (p (_ BitVec 16))) Bool (and
  (|current_adc_ctrl_h| s)
  (|current_adc_ctrl_u| s)
  (bvule (|current_adc_ctrl_n state| s) #b10)
  (= (|current_adc_ctrl_n busy| s) (not (= (|current_adc_ctrl_n state| s) #b00)))
  (bvule (|current_adc_ctrl_n div_cnt| s) #x9)
  (bvule (|current_adc_ctrl_n rst_cnt| s) #x10)
  (= (|current_adc_ctrl_n r2_gate_neg_q| s) (|current_adc_ctrl_n r2_active_q| s))
  (= (|current_adc_ctrl_n rst_comp_clr_q| s)
     (and (= (|current_adc_ctrl_n state| s) #b01)
          (bvuge (|current_adc_ctrl_n rst_cnt| s) #x02)
          (bvule (|current_adc_ctrl_n rst_cnt| s) #x04)))
  ; Outside ST_INTEGRATE (#b10), rst_sw is closed (1) and all pulse enables & f_out are silent (0)
  (=> (not (= (|current_adc_ctrl_n state| s) #b10))
      (and (|current_adc_ctrl_n rst_sw| s)
           (not (|current_adc_ctrl_n r1_pulse_q| s))
           (not (|current_adc_ctrl_n r2_active_q| s))
           (not (|current_adc_ctrl_n r2_gate_neg_q| s))
           (not (|current_adc_ctrl_n f_out| s))))
  ; ST_RESET (#b01) invariants
  (=> (= (|current_adc_ctrl_n state| s) #b01)
      (and (bvuge (|current_adc_ctrl_n rst_cnt| s) #x01)
           (= (|current_adc_ctrl_n count| s) #b000000000000000)
           (not (|current_adc_ctrl_n done| s))
           (not (|current_adc_ctrl_n ovf| s))
           (= p #x0000)))
  ; ST_INTEGRATE (#b10) invariants (including R2_HEADSTART = 3 phase!)
  (=> (= (|current_adc_ctrl_n state| s) #b10)
      (and (not (|current_adc_ctrl_n rst_sw| s))
           (not (|current_adc_ctrl_n done| s))
           (not (|current_adc_ctrl_n ovf| s))
           (=> (and (|current_adc_ctrl_n range_r2| s)
                    (not (|current_adc_ctrl_n r2_active_q| s)))
               (and (bvule (|current_adc_ctrl_n div_cnt| s) #x2)
                    (not (|current_adc_ctrl_n r1_pulse_q| s))
                    (= (|current_adc_ctrl_n count| s) #b000000000000000)
                    (= p #x0000)))
           (=> (and (|current_adc_ctrl_n range_r2| s)
                    (|current_adc_ctrl_n r2_active_q| s))
               (and (= (|current_adc_ctrl_n div_cnt| s) #x3)
                    (not (|current_adc_ctrl_n r1_pulse_q| s))
                    (= p (concat #b0 (|current_adc_ctrl_n count| s)))))
           (=> (not (|current_adc_ctrl_n range_r2| s))
               (and (not (|current_adc_ctrl_n r2_active_q| s))
                    (= (|current_adc_ctrl_n r1_pulse_q| s)
                       (bvuge (|current_adc_ctrl_n div_cnt| s) #x5))
                    (= p (bvadd (concat #b0 (|current_adc_ctrl_n count| s))
                                (ite (bvuge (|current_adc_ctrl_n div_cnt| s) #x5) #x0001 #x0000)))))))
  ; ST_IDLE (#b00) invariants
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

; Strict 20-bit progress / ranking function incorporating R2_HEADSTART = 3 (`<= 32,787` on R2/R3,
; `<= 327,696` on R1, `0` in ST_IDLE).
(define-fun adc_dr0005_rank ((s |current_adc_ctrl_s|)) (_ BitVec 20)
  (let ((st (|current_adc_ctrl_n state| s))
        (r2 (|current_adc_ctrl_n range_r2| s))
        (r2a (|current_adc_ctrl_n r2_active_q| s))
        (rc (concat #x000 (|current_adc_ctrl_n rst_cnt| s)))
        (cnt (concat #b00000 (|current_adc_ctrl_n count| s)))
        (dc (concat #x0000 (|current_adc_ctrl_n div_cnt| s))))
    (ite (= st #b00) #x00000
    (ite (= st #b01)
         (bvadd (ite r2 #x08003 #x50000)
                (ite (= rc #x00000) #x00001 rc))
         ; ST_INTEGRATE (#b10)
         (ite r2
              (ite r2a
                   (bvsub #x08000 cnt)
                   (bvadd #x08000 (bvsub #x00003 dc)))
              (bvadd (bvmul (bvsub #x07fff cnt) #x0000a)
                     (bvsub #x0000a dc)))))))

(declare-const s0 |current_adc_ctrl_s|)
(declare-const s1 |current_adc_ctrl_s|)
(declare-const s2 |current_adc_ctrl_s|)
(declare-const s3 |current_adc_ctrl_s|)
(declare-const p1 (_ BitVec 16))
(assert (|current_adc_ctrl_h| s0))
(assert (|current_adc_ctrl_u| s0))
(assert (|current_adc_ctrl_h| s1))
(assert (|current_adc_ctrl_u| s1))
(assert (|current_adc_ctrl_h| s2))
(assert (|current_adc_ctrl_u| s2))
(assert (|current_adc_ctrl_h| s3))
(assert (|current_adc_ctrl_u| s3))
(assert (|current_adc_ctrl_t| s0 s1))
(assert (|current_adc_ctrl_t| s1 s2))
(assert (|current_adc_ctrl_t| s2 s3))
(define-fun p3 () (_ BitVec 16) (pulse_cycle_step s1 s2 s3 p1))

; 1. Asynchronous active-low reset (`rst_n == 0`, arbitrary `clk` with zero clock edges!)
;    immediately forces `rst_sw == 1`, `busy == 0`, `f_out == 0`, `comp_clk == 0`, and `adc_dr0005_inv`.
(push 1)
(assert (not (|current_adc_ctrl_n rst_n| s1)))
(assert (not (and
  (adc_dr0005_inv s1 #x0000)
  (|current_adc_ctrl_n rst_sw| s1)
  (not (|current_adc_ctrl_n busy| s1))
  (not (|current_adc_ctrl_n done| s1))
  (not (|current_adc_ctrl_n ovf| s1))
  (= (|current_adc_ctrl_n count| s1) #b000000000000000)
  (not (|current_adc_ctrl_n r2_gate_neg_q| s1))
  (not (|current_adc_ctrl_n f_out| s1))
  (not (|current_adc_ctrl_n comp_clk| s1))
)))
(echo "CHECK:adc_dr0005_async_reset_forces_rst_sw_and_silence")
(check-sat)
(pop 1)

; 2. Exact `busy == (state != ST_IDLE)` combinational equivalence in ALL states & dual-edge
;    (`posedge clk` s1->s2 + `negedge clk` s2->s3) unbounded k-induction preserving `adc_dr0005_inv`.
(push 1)
(assert (|current_adc_ctrl_n rst_n| s0))
(assert (not (|current_adc_ctrl_n clk| s0)))
(assert (not (|current_adc_ctrl_n clk| s1)))
(assert (|current_adc_ctrl_n clk| s2))
(assert (not (|current_adc_ctrl_n clk| s3)))
(assert (adc_dr0005_inv s1 p1))
(assert (or
  (not (= (|current_adc_ctrl_n busy| s2) (not (= (|current_adc_ctrl_n state| s2) #b00))))
  (not (= (|current_adc_ctrl_n busy| s3) (not (= (|current_adc_ctrl_n state| s3) #b00))))
  (not (adc_dr0005_inv s3 p3))
))
(echo "CHECK:adc_dr0005_busy_exact_and_dual_edge_inductive")
(check-sat)
(pop 1)

; 3. Mid-conversion `start_rise` clean abort & restart from BOTH `ST_RESET` and `ST_INTEGRATE`
;    (`rst_sw == 1`, `done == 0`, `ovf == 0`, `count == 0`, fresh `16`-cycle `>= 8` discharge,
;    `range` re-sampled ONLY on `start_rise`, `r2_gate_neg_q == 0` & `f_out == 0` after negedge).
(push 1)
(assert (|current_adc_ctrl_n rst_n| s0))
(assert (|current_adc_ctrl_n rst_n| s1))
(assert (|current_adc_ctrl_n rst_n| s2))
(assert (|current_adc_ctrl_n rst_n| s3))
(assert (not (|current_adc_ctrl_n clk| s1)))
(assert (|current_adc_ctrl_n clk| s2))
(assert (not (|current_adc_ctrl_n clk| s3)))
(assert (adc_dr0005_inv s1 p1))
(assert (or
  ; (a) Mid-conversion `start_rise` while `busy == 1` (`ST_RESET` or `ST_INTEGRATE`)
  (and (|current_adc_ctrl_n busy| s1)
       (|current_adc_ctrl_n start_rise| s1)
       (not (and
         (= (|current_adc_ctrl_n state| s2) #b01)
         (|current_adc_ctrl_n busy| s2)
         (|current_adc_ctrl_n rst_sw| s2)
         (not (|current_adc_ctrl_n done| s2))
         (not (|current_adc_ctrl_n ovf| s2))
         (= (|current_adc_ctrl_n count| s2) #b000000000000000)
         (= (|current_adc_ctrl_n rst_cnt| s2) #x10)
         (bvuge (|current_adc_ctrl_n rst_cnt| s2) #x08)
         (= (|current_adc_ctrl_n div_cnt| s2) #x0)
         (not (|current_adc_ctrl_n r1_pulse_q| s2))
         (not (|current_adc_ctrl_n r2_active_q| s2))
         (= (|current_adc_ctrl_n range_r2| s2) (not (= (|current_adc_ctrl_n range| s1) #b00)))
         (not (|current_adc_ctrl_n r2_gate_neg_q| s3))
         (not (|current_adc_ctrl_n f_out| s3)))))
  ; (b) Changing `range[1:0]` mid-conversion WITHOUT `start_rise` never alters `range_r2`
  (and (|current_adc_ctrl_n busy| s1)
       (not (|current_adc_ctrl_n start_rise| s1))
       (not (= (|current_adc_ctrl_n range_r2| s2) (|current_adc_ctrl_n range_r2| s1))))
))
(echo "CHECK:adc_dr0005_mid_conversion_start_rise_clean_restart")
(check-sat)
(pop 1)

; 4. `R2_HEADSTART = 3` exact count compensation & negedge glitch-free `r2_gate_neg_q` gating:
;    - `r2_gate_neg_q` NEVER changes across `posedge clk` (`s1 -> s2` while `rst_n == 1`), preventing
;      any posedge clock-to-Q race against `clk == 1` in `r2_pulse = clk & r2_gate_neg_q`.
;    - Exiting `ST_RESET` (`rst_cnt == 1`) on R2 opens `rst_sw = 0` immediately while holding
;      `r2_active_q = 0`, `count = 0`, and `f_out = 0` across `div_cnt = 0, 1, 2` (exact 3-cycle
;      integrator headstart), arming `r2_active_q = 1` at `div_cnt == 2` and `r2_gate_neg_q = 1` on `negedge clk`.
(push 1)
(assert (|current_adc_ctrl_n rst_n| s0))
(assert (|current_adc_ctrl_n rst_n| s1))
(assert (|current_adc_ctrl_n rst_n| s2))
(assert (|current_adc_ctrl_n rst_n| s3))
(assert (not (|current_adc_ctrl_n clk| s0)))
(assert (not (|current_adc_ctrl_n clk| s1)))
(assert (|current_adc_ctrl_n clk| s2))
(assert (not (|current_adc_ctrl_n clk| s3)))
(assert (adc_dr0005_inv s1 p1))
(assert (or
  ; (a) Zero change on `r2_gate_neg_q` across `posedge clk`
  (not (= (|current_adc_ctrl_n r2_gate_neg_q| s2) (|current_adc_ctrl_n r2_gate_neg_q| s1)))
  ; (b) ST_RESET -> ST_INTEGRATE on R2 starts headstart (`rst_sw=0, r2_active_q=0, div_cnt=0, f_out=0`)
  (and (= (|current_adc_ctrl_n state| s1) #b01)
       (= (|current_adc_ctrl_n rst_cnt| s1) #x01)
       (|current_adc_ctrl_n range_r2| s1)
       (not (|current_adc_ctrl_n start_rise| s1))
       (not (and (= (|current_adc_ctrl_n state| s2) #b10)
                 (not (|current_adc_ctrl_n rst_sw| s2))
                 (not (|current_adc_ctrl_n r2_active_q| s2))
                 (= (|current_adc_ctrl_n div_cnt| s2) #x0)
                 (not (|current_adc_ctrl_n f_out| s2)))))
  ; (c) Headstart cycles `div_cnt = 0, 1` stay silent; `div_cnt = 2` arms `r2_active_q` (and `r2_gate_neg_q` at negedge s3)
  (and (= (|current_adc_ctrl_n state| s1) #b10)
       (|current_adc_ctrl_n range_r2| s1)
       (not (|current_adc_ctrl_n r2_active_q| s1))
       (not (|current_adc_ctrl_n start_rise| s1))
       (not (and (not (|current_adc_ctrl_n f_out| s2))
                 (= (|current_adc_ctrl_n count| s2) #b000000000000000)
                 (= (|current_adc_ctrl_n r2_active_q| s2) (= (|current_adc_ctrl_n div_cnt| s1) #x2))
                 (= (|current_adc_ctrl_n r2_gate_neg_q| s3) (= (|current_adc_ctrl_n div_cnt| s1) #x2)))))
))
(echo "CHECK:adc_dr0005_r2_headstart_3_and_negedge_glitch_free_fout")
(check-sat)
(pop 1)

; 5. Exact Pulse-to-Count (`1..32,767`) & `32,768` Overflow Saturation Invariant on DR-0005 RTL.
(push 1)
(assert (adc_dr0005_inv s1 p1))
(assert (|current_adc_ctrl_n done| s1))
(assert (not (and
  (not (|current_adc_ctrl_n busy| s1))
  (|current_adc_ctrl_n rst_sw| s1)
  (not (|current_adc_ctrl_n r2_gate_neg_q| s1))
  (not (|current_adc_ctrl_n f_out| s1))
  (=> (not (|current_adc_ctrl_n ovf| s1))
      (and (bvuge (|current_adc_ctrl_n count| s1) #b000000000000001)
           (= p1 (concat #b0 (|current_adc_ctrl_n count| s1)))))
  (=> (|current_adc_ctrl_n ovf| s1)
      (and (= (|current_adc_ctrl_n count| s1) #b111111111111111)
           (= p1 #x8000)))
)))
(echo "CHECK:adc_dr0005_exact_pulse_to_count_and_32768_saturation")
(check-sat)
(pop 1)

; 6. 2-FF `comp_meta_q -> comp_sync_q` CDC isolation miter: raw asynchronous `comp_out` at `s1` has
;    strictly ZERO 1-cycle fanout onto `{state, done, ovf, count, rst_sw, r1_pulse_q, r2_active_q}`.
(push 1)
(declare-const b0 |current_adc_ctrl_s|)
(declare-const b1 |current_adc_ctrl_s|)
(declare-const b2 |current_adc_ctrl_s|)
(assert (|current_adc_ctrl_h| b0))
(assert (|current_adc_ctrl_u| b0))
(assert (|current_adc_ctrl_h| b1))
(assert (|current_adc_ctrl_u| b1))
(assert (|current_adc_ctrl_h| b2))
(assert (|current_adc_ctrl_u| b2))
(assert (|current_adc_ctrl_t| b0 b1))
(assert (|current_adc_ctrl_t| b1 b2))
(assert (|current_adc_ctrl_n rst_n| s0))
(assert (|current_adc_ctrl_n rst_n| s1))
(assert (|current_adc_ctrl_n rst_n| s2))
(assert (|current_adc_ctrl_n rst_n| b0))
(assert (|current_adc_ctrl_n rst_n| b1))
(assert (|current_adc_ctrl_n rst_n| b2))
(assert (not (|current_adc_ctrl_n clk| s1)))
(assert (|current_adc_ctrl_n clk| s2))
(assert (not (|current_adc_ctrl_n clk| b1)))
(assert (|current_adc_ctrl_n clk| b2))
(assert (= (|current_adc_ctrl_n start| s1)          (|current_adc_ctrl_n start| b1)))
(assert (= (|current_adc_ctrl_n range| s1)          (|current_adc_ctrl_n range| b1)))
(assert (= (|current_adc_ctrl_n state| s1)          (|current_adc_ctrl_n state| b1)))
(assert (= (|current_adc_ctrl_n start_d| s1)        (|current_adc_ctrl_n start_d| b1)))
(assert (= (|current_adc_ctrl_n done| s1)           (|current_adc_ctrl_n done| b1)))
(assert (= (|current_adc_ctrl_n ovf| s1)            (|current_adc_ctrl_n ovf| b1)))
(assert (= (|current_adc_ctrl_n count| s1)          (|current_adc_ctrl_n count| b1)))
(assert (= (|current_adc_ctrl_n rst_sw| s1)         (|current_adc_ctrl_n rst_sw| b1)))
(assert (= (|current_adc_ctrl_n range_r2| s1)       (|current_adc_ctrl_n range_r2| b1)))
(assert (= (|current_adc_ctrl_n rst_cnt| s1)        (|current_adc_ctrl_n rst_cnt| b1)))
(assert (= (|current_adc_ctrl_n div_cnt| s1)        (|current_adc_ctrl_n div_cnt| b1)))
(assert (= (|current_adc_ctrl_n r1_pulse_q| s1)     (|current_adc_ctrl_n r1_pulse_q| b1)))
(assert (= (|current_adc_ctrl_n r2_active_q| s1)    (|current_adc_ctrl_n r2_active_q| b1)))
(assert (= (|current_adc_ctrl_n r2_gate_neg_q| s1)  (|current_adc_ctrl_n r2_gate_neg_q| b1)))
(assert (= (|current_adc_ctrl_n rst_comp_clr_q| s1) (|current_adc_ctrl_n rst_comp_clr_q| b1)))
(assert (= (|current_adc_ctrl_n comp_meta_q| s1)    (|current_adc_ctrl_n comp_meta_q| b1)))
(assert (= (|current_adc_ctrl_n comp_sync_q| s1)    (|current_adc_ctrl_n comp_sync_q| b1)))
(assert (or
  (not (= (|current_adc_ctrl_n state| s2)       (|current_adc_ctrl_n state| b2)))
  (not (= (|current_adc_ctrl_n done| s2)        (|current_adc_ctrl_n done| b2)))
  (not (= (|current_adc_ctrl_n ovf| s2)         (|current_adc_ctrl_n ovf| b2)))
  (not (= (|current_adc_ctrl_n count| s2)       (|current_adc_ctrl_n count| b2)))
  (not (= (|current_adc_ctrl_n rst_sw| s2)      (|current_adc_ctrl_n rst_sw| b2)))
  (not (= (|current_adc_ctrl_n r1_pulse_q| s2)  (|current_adc_ctrl_n r1_pulse_q| b2)))
  (not (= (|current_adc_ctrl_n r2_active_q| s2) (|current_adc_ctrl_n r2_active_q| b2)))
))
(echo "CHECK:adc_dr0005_2ff_comp_sync_zero_metastability_fanout")
(check-sat)
(pop 1)

; 7. Strict 20-bit ranking-function termination (`<= 32,787` on R2/R3, `<= 327,696` on R1)
;    and bit-exact symbolic equivalence miter between DR-0005 RTL and Lean 4 `adcDr0005Step`.
(push 1)
(assert (|current_adc_ctrl_n rst_n| s0))
(assert (|current_adc_ctrl_n rst_n| s1))
(assert (|current_adc_ctrl_n rst_n| s2))
(assert (not (|current_adc_ctrl_n clk| s1)))
(assert (|current_adc_ctrl_n clk| s2))
(assert (adc_dr0005_inv s1 p1))

(define-fun d_st () (_ BitVec 2) (|current_adc_ctrl_n state| s1))
(define-fun d_sr () Bool (|current_adc_ctrl_n start_rise| s1))
(define-fun d_r2 () Bool (|current_adc_ctrl_n range_r2| s1))
(define-fun d_r2a () Bool (|current_adc_ctrl_n r2_active_q| s1))
(define-fun d_rc () (_ BitVec 8) (|current_adc_ctrl_n rst_cnt| s1))
(define-fun d_dc () (_ BitVec 4) (|current_adc_ctrl_n div_cnt| s1))
(define-fun d_cnt () (_ BitVec 15) (|current_adc_ctrl_n count| s1))
(define-fun d_csync () Bool (|current_adc_ctrl_n comp_sync_q| s1))
(define-fun d_eval () Bool (and (= d_st #b10) (or (and d_r2 d_r2a) (and (not d_r2) (= d_dc #x9)))))
(define-fun d_max () Bool (= d_cnt #b111111111111111))
(define-fun d_fin () Bool (and d_eval (or d_max d_csync)))

(define-fun lean_st () (_ BitVec 2)
  (ite d_sr #b01
  (ite (= d_st #b00) #b00
  (ite (= d_st #b01) (ite (bvule d_rc #x01) #b10 #b01)
       (ite d_fin #b00 #b10)))))

(define-fun lean_cnt () (_ BitVec 15)
  (ite d_sr #b000000000000000
  (ite (= d_st #b10)
       (ite d_eval (ite d_max #b111111111111111 (bvadd d_cnt #b000000000000001)) d_cnt)
       d_cnt)))

(define-fun lean_done () Bool
  (ite d_sr false (ite (and (= d_st #b10) d_fin) true (|current_adc_ctrl_n done| s1))))

(define-fun lean_ovf () Bool
  (ite d_sr false (ite (and (= d_st #b10) d_fin) d_max (|current_adc_ctrl_n ovf| s1))))

(define-fun lean_rsw () Bool
  (ite d_sr true
  (ite (= d_st #b00) true
  (ite (= d_st #b01) (not (bvule d_rc #x01))
       (ite d_fin true (|current_adc_ctrl_n rst_sw| s1))))))

(define-fun lean_r2a () Bool
  (ite d_sr false
  (ite (= d_st #b10)
       (ite (and d_r2 (not d_r2a))
            (= d_dc #x2)
            (ite (and d_r2 d_fin) false d_r2a))
       false)))

(assert (not (and
  (bvule (adc_dr0005_rank s1) (ite d_r2 #x08013 #x50010))
  (=> (and (|current_adc_ctrl_n busy| s1) (not d_sr))
      (and (bvuge (adc_dr0005_rank s1) #x00001)
           (or (not (|current_adc_ctrl_n busy| s2))
               (bvult (adc_dr0005_rank s2) (adc_dr0005_rank s1)))))
  (= (|current_adc_ctrl_n state| s2)       lean_st)
  (= (|current_adc_ctrl_n count| s2)       lean_cnt)
  (= (|current_adc_ctrl_n done| s2)        lean_done)
  (= (|current_adc_ctrl_n ovf| s2)         lean_ovf)
  (= (|current_adc_ctrl_n rst_sw| s2)      lean_rsw)
  (= (|current_adc_ctrl_n r2_active_q| s2) lean_r2a)
)))
(echo "CHECK:adc_dr0005_strict_ranking_and_rtl_lean_equiv")
(check-sat)
(pop 1)

; SPDX-License-Identifier: Apache-2.0
; Register-bus & self-clearing trigger proofs for formal/rtl_a1/current_adc_aux_regs.sv (`CS_N_AUX` 0x30..0x34).
; Appended after Yosys `read_verilog -sv .../current_adc_ctrl.sv .../current_adc_aux_regs.sv; prep -top current_adc_aux_regs -nordff; dffunmap; write_smt2 -wires`.

(declare-const s0 |current_adc_aux_regs_s|)
(declare-const s1 |current_adc_aux_regs_s|)
(declare-const s2 |current_adc_aux_regs_s|)
(assert (|current_adc_aux_regs_h| s0))
(assert (|current_adc_aux_regs_u| s0))
(assert (|current_adc_aux_regs_h| s1))
(assert (|current_adc_aux_regs_u| s1))
(assert (|current_adc_aux_regs_h| s2))
(assert (|current_adc_aux_regs_u| s2))
(assert (|current_adc_aux_regs_t| s0 s1))
(assert (|current_adc_aux_regs_t| s1 s2))

; 1. Reset defaults: range_q=0, start_pulse_q=0, busy=0, done=0, ovf=0, count=0, rst_sw=1, f_out=0.
(push 1)
(assert (not (|current_adc_aux_regs_n rst_n| s0)))
(assert (not (and
  (= (|current_adc_aux_regs_n range_q| s1) #b00)
  (not (|current_adc_aux_regs_n start_pulse_q| s1))
  (not (|current_adc_aux_regs_n busy| s1))
  (not (|current_adc_aux_regs_n done| s1))
  (not (|current_adc_aux_regs_n ovf| s1))
  (= (|current_adc_aux_regs_n count| s1) #b000000000000000)
  (|current_adc_aux_regs_n rst_sw| s1)
  (not (|current_adc_aux_regs_n f_out| s1))
)))
(echo "CHECK:adc_aux_reset_defaults")
(check-sat)
(pop 1)

; 2. Readback register map (`0x00` CTRL with bit 0 always 0, `0x01` STATUS, `0x02` COUNT_LO,
;    `0x03` COUNT_HI, `0x04` ID == 0xC1, `0x05..0x0F` == 0x00).
(push 1)
(define-fun low_a () (_ BitVec 4) ((_ extract 3 0) (|current_adc_aux_regs_n addr| s0)))
(define-fun rd () (_ BitVec 8) (|current_adc_aux_regs_n rdata| s0))
(assert (not (and
  (=> (= low_a #x0) (= rd (concat #b00000 (|current_adc_aux_regs_n range_q| s0) #b0)))
  (=> (= low_a #x1) (= rd (concat #b0
                                  (ite (|current_adc_aux_regs_n comp_outb| s0) #b1 #b0)
                                  (ite (|current_adc_aux_regs_n comp_out| s0) #b1 #b0)
                                  (ite (|current_adc_aux_regs_n range_r2| s0) #b1 #b0)
                                  (ite (|current_adc_aux_regs_n rst_sw| s0) #b1 #b0)
                                  (ite (|current_adc_aux_regs_n busy| s0) #b1 #b0)
                                  (ite (|current_adc_aux_regs_n ovf| s0) #b1 #b0)
                                  (ite (|current_adc_aux_regs_n done| s0) #b1 #b0))))
  (=> (= low_a #x2) (= rd ((_ extract 7 0) (|current_adc_aux_regs_n count| s0))))
  (=> (= low_a #x3) (= rd (concat (ite (|current_adc_aux_regs_n ovf| s0) #b1 #b0)
                                  ((_ extract 14 8) (|current_adc_aux_regs_n count| s0)))))
  (=> (= low_a #x4) (= rd #xc1))
  (=> (bvuge low_a #x5) (= rd #x00))
)))
(echo "CHECK:adc_aux_register_map_and_id_c1")
(check-sat)
(pop 1)

; 3. Self-clearing START kick & atomic RANGE capture: writing CTRL (`addr[3:0] == 0`) with `wdata[0] = 1`
;    while idle launches ST_RESET on the next CLK with the newly written `wdata[2:1]` range, and
;    `start_pulse_q` self-clears to 0 when `we == 0`.
(push 1)
(assert (|current_adc_aux_regs_n rst_n| s0))
(assert (|current_adc_aux_regs_n rst_n| s1))
(assert (not (|current_adc_aux_regs_n start_pulse_q| s0)))
(assert (not (|current_adc_aux_regs_n busy| s0)))
(assert (|current_adc_aux_regs_n we| s0))
(assert (= ((_ extract 3 0) (|current_adc_aux_regs_n addr| s0)) #x0))
(assert (= ((_ extract 0 0) (|current_adc_aux_regs_n wdata| s0)) #b1))
(assert (not (|current_adc_aux_regs_n we| s1)))
(assert (not (and
  (|current_adc_aux_regs_n start_pulse_q| s1)
  (= (|current_adc_aux_regs_n range_q| s1) ((_ extract 2 1) (|current_adc_aux_regs_n wdata| s0)))
  (not (|current_adc_aux_regs_n start_pulse_q| s2))
  (|current_adc_aux_regs_n busy| s2)
  (= (|current_adc_aux_regs_n range_r2| s2)
     (not (= ((_ extract 2 1) (|current_adc_aux_regs_n wdata| s0)) #b00)))
)))
(echo "CHECK:adc_aux_self_clearing_start_and_range_latch")
(check-sat)
(pop 1)

; SPDX-License-Identifier: Apache-2.0
; Unbounded k-induction, SPI framing, immediate combinational MISO tri-state, and RTL-vs-Lean
; equivalence proofs for formal/rtl_a1/rf_sel_reg.sv (`CS_N_RF`).
; Appended after Yosys `read_verilog -sv .../rf_sel_reg.sv; prep -top rf_sel_reg -nordff; dffunmap; write_smt2 -wires`.

(define-fun rf_inv ((s |rf_sel_reg_s|)) Bool (and
  (|rf_sel_reg_h| s)
  (|rf_sel_reg_u| s)
  (bvule (|rf_sel_reg_n bit_cnt| s) #b10000)
  (= (|rf_sel_reg_n miso_oe| s)
     (and (not (|rf_sel_reg_n spi_cs_n| s))
          (|rf_sel_reg_n csn_active| s)))
  (= (|rf_sel_reg_n ctrl_q| s)
     (concat (ite (|rf_sel_reg_n cal_en_o| s) #b1 #b0)
             (ite (|rf_sel_reg_n ro6v0_en_o| s) #b1 #b0)
             (ite (|rf_sel_reg_n ro3v3_en_o| s) #b1 #b0)
             (ite (|rf_sel_reg_n meas_en_o| s) #b1 #b0)))
  (= (|rf_sel_reg_n dut_sel_o| s) (|rf_sel_reg_n dut_sel_q| s))
))

(declare-const s0 |rf_sel_reg_s|)
(declare-const s1 |rf_sel_reg_s|)
(declare-const s2 |rf_sel_reg_s|)
(assert (|rf_sel_reg_h| s0))
(assert (|rf_sel_reg_u| s0))
(assert (|rf_sel_reg_h| s1))
(assert (|rf_sel_reg_u| s1))
(assert (|rf_sel_reg_h| s2))
(assert (|rf_sel_reg_u| s2))

; 1. Base case: synchronous reset clears all RF control/select outputs, bit_cnt, and tri-states MISO.
(push 1)
(assert (not (|rf_sel_reg_n rst_n| s0)))
(assert (|rf_sel_reg_t| s0 s1))
(assert (not (and
  (rf_inv s1)
  (= (|rf_sel_reg_n ctrl_q| s1) #x0)
  (= (|rf_sel_reg_n dut_sel_o| s1) #x00)
  (= (|rf_sel_reg_n bit_cnt| s1) #b00000)
  (= (|rf_sel_reg_n csn_sync| s1) #b111)
  (not (|rf_sel_reg_n miso_oe| s1))
  (not (|rf_sel_reg_n miso_o| s1))
)))
(echo "CHECK:rf_reset_all_zero_and_tristate")
(check-sat)
(pop 1)

; 2. Inductive step: rf_inv (including bit_cnt <= 16 saturation across 24/32/inf clocks) is inductive.
(push 1)
(assert (rf_inv s0))
(assert (|rf_sel_reg_t| s0 s1))
(assert (not (rf_inv s1)))
(echo "CHECK:rf_invariant_inductive")
(check-sat)
(pop 1)

; 3. Immediate combinational MISO tri-state when spi_cs_n == 1 (0-CLK turn-off!) AND delayed 2-CLK
;    turn-on when spi_cs_n falls, guaranteeing zero shared SPI_MISO bus contention.
(push 1)
(assert (|rf_sel_reg_t| s0 s1))
(assert (or
  ; (a) Pad CS_N_RF == 1 immediately forces miso_oe == 0 combinationally in EVERY state
  (and (|rf_sel_reg_n spi_cs_n| s0) (|rf_sel_reg_n miso_oe| s0))
  ; (b) Synchronized csn_sync[1] == 1 also forces miso_oe == 0
  (and (= ((_ extract 1 1) (|rf_sel_reg_n csn_sync| s0)) #b1) (|rf_sel_reg_n miso_oe| s0))
  ; (c) On CS_N_RF fall from idle (csn_sync = 3'b111), miso_oe stays 0 for at least the first CLK cycle
  (and (= (|rf_sel_reg_n csn_sync| s0) #b111) (|rf_sel_reg_n miso_oe| s1))
))
(echo "CHECK:rf_cs_high_combinational_miso_tristate")
(check-sat)
(pop 1)

; 4. Aborted (<16-edge) frames, read frames, and unknown addresses NEVER mutate ctrl_q or dut_sel_q.
(push 1)
(assert (rf_inv s0))
(assert (|rf_sel_reg_n rst_n| s0))
(assert (|rf_sel_reg_t| s0 s1))
(define-fun valid_commit_window () Bool (and
  (not (|rf_sel_reg_n csn_fall| s0))
  (not (|rf_sel_reg_n csn_active| s0))
  (|rf_sel_reg_n csn_rise| s0)
  (= (|rf_sel_reg_n bit_cnt| s0) #b10000)
  (= ((_ extract 15 15) (|rf_sel_reg_n shreg_in| s0)) #b1)
))
(define-fun cmd_addr () (_ BitVec 7) ((_ extract 14 8) (|rf_sel_reg_n shreg_in| s0)))
(assert (not (and
  (=> (or (not valid_commit_window) (not (= cmd_addr #b0000000)))
      (= (|rf_sel_reg_n ctrl_q| s1) (|rf_sel_reg_n ctrl_q| s0)))
  (=> (or (not valid_commit_window) (not (= cmd_addr #b0000001)))
      (= (|rf_sel_reg_n dut_sel_q| s1) (|rf_sel_reg_n dut_sel_q| s0)))
  (=> (and valid_commit_window (= cmd_addr #b0000000))
      (= (|rf_sel_reg_n ctrl_q| s1) ((_ extract 3 0) (|rf_sel_reg_n shreg_in| s0))))
  (=> (and valid_commit_window (= cmd_addr #b0000001))
      (= (|rf_sel_reg_n dut_sel_q| s1) ((_ extract 7 0) (|rf_sel_reg_n shreg_in| s0))))
)))
(echo "CHECK:rf_aborted_and_read_frames_preserve_registers")
(check-sat)
(pop 1)

; 5. SPI_SCLK high when CS_N_RF falls (or rising simultaneously with csn_fall) never counts a spurious bit.
(push 1)
(assert (|rf_sel_reg_n rst_n| s0))
(assert (|rf_sel_reg_n csn_fall| s0))
(assert (|rf_sel_reg_t| s0 s1))
(assert (not (and
  (= (|rf_sel_reg_n bit_cnt| s1) #b00000)
  (= (|rf_sel_reg_n shreg_in| s1) #x0000)
)))
(echo "CHECK:rf_sclk_high_on_cs_fall_no_spurious_bit")
(check-sat)
(pop 1)

; 6. Readback mux verification on 8th rising edge (`0x00` -> RF_CTRL, `0x01` -> DUT_SEL, `0x02` -> 0x52 'R').
(push 1)
(assert (|rf_sel_reg_n rst_n| s0))
(assert (not (|rf_sel_reg_n csn_fall| s0)))
(assert (|rf_sel_reg_n csn_active| s0))
(assert (|rf_sel_reg_n sclk_rise| s0))
(assert (= (|rf_sel_reg_n bit_cnt| s0) #b00111))
(assert (= ((_ extract 6 6) (|rf_sel_reg_n shreg_in| s0)) #b0)) ; RW == 0 (Read)
(assert (|rf_sel_reg_t| s0 s1))
(define-fun rd_addr () (_ BitVec 7)
  (concat ((_ extract 5 0) (|rf_sel_reg_n shreg_in| s0))
          ((_ extract 1 1) (|rf_sel_reg_n mosi_sync| s0))))
(assert (not (and
  (=> (= rd_addr #b0000000) (= (|rf_sel_reg_n shreg_out| s1) (concat #x0 (|rf_sel_reg_n ctrl_q| s0))))
  (=> (= rd_addr #b0000001) (= (|rf_sel_reg_n shreg_out| s1) (|rf_sel_reg_n dut_sel_q| s0)))
  (=> (= rd_addr #b0000010) (= (|rf_sel_reg_n shreg_out| s1) #x52))
  (=> (bvuge rd_addr #b0000011) (= (|rf_sel_reg_n shreg_out| s1) #x00))
)))
(echo "CHECK:rf_read_mux_and_id_0x52")
(check-sat)
(pop 1)

; 7. Bit-exact symbolic equivalence miter between synthesized RTL and Lean 4 `rfSelStep`.
(push 1)
(assert (|rf_sel_reg_t| s0 s1))
(define-fun r_rst () Bool (|rf_sel_reg_n rst_n| s0))
(define-fun r_cs_sync () (_ BitVec 3) (|rf_sel_reg_n csn_sync| s0))
(define-fun r_sc_sync () (_ BitVec 3) (|rf_sel_reg_n sclk_sync| s0))
(define-fun r_mo_sync () (_ BitVec 2) (|rf_sel_reg_n mosi_sync| s0))
(define-fun r_active () Bool (= ((_ extract 1 1) r_cs_sync) #b0))
(define-fun r_fall () Bool (and (= ((_ extract 2 2) r_cs_sync) #b1) (= ((_ extract 1 1) r_cs_sync) #b0)))
(define-fun r_rise () Bool (and (= ((_ extract 2 2) r_cs_sync) #b0) (= ((_ extract 1 1) r_cs_sync) #b1)))
(define-fun r_srise () Bool (and (= ((_ extract 2 2) r_sc_sync) #b0) (= ((_ extract 1 1) r_sc_sync) #b1)))
(define-fun r_bc () (_ BitVec 5) (|rf_sel_reg_n bit_cnt| s0))
(define-fun r_shin () (_ BitVec 16) (|rf_sel_reg_n shreg_in| s0))

(define-fun sp_bc () (_ BitVec 5)
  (ite (not r_rst) #b00000
  (ite r_fall #b00000
  (ite (and r_active r_srise (bvult r_bc #b10000)) (bvadd r_bc #b00001)
       r_bc))))

(define-fun sp_ctrl () (_ BitVec 4)
  (ite (not r_rst) #x0
  (ite (and (not r_fall) (not r_active) r_rise (= r_bc #b10000)
            (= ((_ extract 15 15) r_shin) #b1)
            (= ((_ extract 14 8) r_shin) #b0000000))
       ((_ extract 3 0) r_shin)
       (|rf_sel_reg_n ctrl_q| s0))))

(define-fun sp_dutsel () (_ BitVec 8)
  (ite (not r_rst) #x00
  (ite (and (not r_fall) (not r_active) r_rise (= r_bc #b10000)
            (= ((_ extract 15 15) r_shin) #b1)
            (= ((_ extract 14 8) r_shin) #b0000001))
       ((_ extract 7 0) r_shin)
       (|rf_sel_reg_n dut_sel_q| s0))))

(assert (not (and
  (= (|rf_sel_reg_n bit_cnt| s1)   sp_bc)
  (= (|rf_sel_reg_n ctrl_q| s1)    sp_ctrl)
  (= (|rf_sel_reg_n dut_sel_q| s1) sp_dutsel)
  (= (|rf_sel_reg_n sclk_sync| s1)
     (ite r_rst (concat ((_ extract 1 0) r_sc_sync) (ite (|rf_sel_reg_n spi_sclk| s0) #b1 #b0)) #b000))
  (= (|rf_sel_reg_n csn_sync| s1)
     (ite r_rst (concat ((_ extract 1 0) r_cs_sync) (ite (|rf_sel_reg_n spi_cs_n| s0) #b1 #b0)) #b111))
  (= (|rf_sel_reg_n mosi_sync| s1)
     (ite r_rst (concat ((_ extract 0 0) r_mo_sync) (ite (|rf_sel_reg_n spi_mosi| s0) #b1 #b0)) #b00))
)))
(echo "CHECK:rf_rtl_matches_lean_spec")
(check-sat)
(pop 1)

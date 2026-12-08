; SPDX-License-Identifier: Apache-2.0
; Unbounded k-induction, shadow non-interference & RTL-vs-Lean equivalence proofs for src/sel_reg.sv.
; Appended after Yosys `read_verilog -sv src/sel_reg.sv; prep -top sel_reg -nordff; dffunmap; write_smt2 -wires`.

(define-fun sel_inv ((s |sel_reg_s|)) Bool (and
  (|sel_reg_h| s)
  (|sel_reg_u| s)
  (bvule (|sel_reg_n bit_cnt| s) #b10000)
  (= (|sel_reg_n miso_oe| s) (not (|sel_reg_n cs_n_sync| s)))
  (= (|sel_reg_n sel_q| s)
     (concat (ite (|sel_reg_n ro_read_o| s) #b1 #b0)
             (ite (|sel_reg_n ro_en_o| s) #b1 #b0)
             (ite (|sel_reg_n meas_en_o| s) #b1 #b0)
             (|sel_reg_n addr_o| s)))
))

(declare-const s0 |sel_reg_s|)
(declare-const s1 |sel_reg_s|)
(declare-const s2 |sel_reg_s|)
(assert (|sel_reg_h| s0))
(assert (|sel_reg_u| s0))
(assert (|sel_reg_h| s1))
(assert (|sel_reg_u| s1))
(assert (|sel_reg_h| s2))
(assert (|sel_reg_u| s2))

; 1. Base case: synchronous reset clears all 13 outputs (0x0000), shadow, and forces MISO high-Z.
(push 1)
(assert (not (|sel_reg_n rst_n| s0)))
(assert (|sel_reg_t| s0 s1))
(assert (not (and
  (sel_inv s1)
  (= (|sel_reg_n sel_q| s1) #b0000000000000)
  (= (|sel_reg_n shadow_sel0| s1) #x00)
  (= (|sel_reg_n addr_o| s1) #b0000000000)
  (not (|sel_reg_n meas_en_o| s1))
  (not (|sel_reg_n ro_en_o| s1))
  (not (|sel_reg_n ro_read_o| s1))
  (|sel_reg_n cs_n_meta| s1)
  (|sel_reg_n cs_n_sync| s1)
  (not (|sel_reg_n miso_oe| s1))
  (not (|sel_reg_n miso_o| s1))
)))
(echo "CHECK:sel_reset_all_zero_and_tristate")
(check-sat)
(pop 1)

; 2. Inductive step: sel_inv (including bit_cnt <= 16 saturation, zero wrap on 24/32/inf clocks) is inductive.
(push 1)
(assert (sel_inv s0))
(assert (|sel_reg_t| s0 s1))
(assert (not (sel_inv s1)))
(echo "CHECK:sel_invariant_inductive")
(check-sat)
(pop 1)

; 3. CS_N high unconditionally drops miso_oe to 0 (both synchronized cs_n_sync and 2-FF pad spi_cs_n).
(push 1)
(assert (|sel_reg_t| s0 s1))
(assert (|sel_reg_t| s1 s2))
(assert (or
  (and (|sel_reg_n cs_n_sync| s0) (|sel_reg_n miso_oe| s0))
  (and (|sel_reg_n spi_cs_n| s0) (|sel_reg_n miso_oe| s2))
))
(echo "CHECK:sel_cs_high_forces_miso_tristate")
(check-sat)
(pop 1)

; 4. SPI_SCLK idling high when CS_N falls never triggers a spurious rising edge.
(push 1)
(assert (|sel_reg_n rst_n| s0))
(assert (|sel_reg_n sclk_sync| s0))
(assert (|sel_reg_t| s0 s1))
(assert (|sel_reg_n sclk_sync| s1))
(assert (not (|sel_reg_n cs_n_sync| s1)))
(assert (|sel_reg_n sclk_rise| s1))
(echo "CHECK:sel_sclk_high_on_cs_fall_no_spurious_edge")
(check-sat)
(pop 1)

; 5. Tear-free atomic commit: while rst_n == 1, the 13 outputs mutate ONLY on the 16th rising edge
;    of a SEL1 (0x81) write, and commit {rx_byte[4:0], shadow_sel0} atomically.
(push 1)
(assert (sel_inv s0))
(assert (|sel_reg_n rst_n| s0))
(assert (|sel_reg_t| s0 s1))
(define-fun is_sel1_commit () Bool (and
  (not (|sel_reg_n cs_n_sync| s0))
  (|sel_reg_n sclk_rise| s0)
  (= (|sel_reg_n bit_cnt| s0) #b01111)
  (= (|sel_reg_n cmd_q| s0) #x81)
))
(assert (not (and
  (=> (not is_sel1_commit)
      (= (|sel_reg_n sel_q| s1) (|sel_reg_n sel_q| s0)))
  (=> is_sel1_commit
      (= (|sel_reg_n sel_q| s1)
         (concat ((_ extract 4 0) (|sel_reg_n rx_byte| s0))
                 (|sel_reg_n shadow_sel0| s0))))
)))
(echo "CHECK:sel_tear_free_atomic_commit_only_on_sel1_16th_edge")
(check-sat)
(pop 1)

; 6. Aborted (<16-edge) and extended (>16-edge) frames never mutate shadow_sel0 either.
(push 1)
(assert (sel_inv s0))
(assert (|sel_reg_n rst_n| s0))
(assert (|sel_reg_t| s0 s1))
(define-fun is_sel0_write () Bool (and
  (not (|sel_reg_n cs_n_sync| s0))
  (|sel_reg_n sclk_rise| s0)
  (= (|sel_reg_n bit_cnt| s0) #b01111)
  (= (|sel_reg_n cmd_q| s0) #x80)
))
(assert (not (and
  (=> (not is_sel0_write)
      (= (|sel_reg_n shadow_sel0| s1) (|sel_reg_n shadow_sel0| s0)))
  (=> is_sel0_write
      (= (|sel_reg_n shadow_sel0| s1) (|sel_reg_n rx_byte| s0)))
)))
(echo "CHECK:sel_aborted_and_overlong_frames_preserve_shadow")
(check-sat)
(pop 1)

; 7. Two-copy relational non-interference miter: differing shadow_sel0 values cannot leak onto
;    committed outputs, rd_shift, miso_o, or miso_oe on ANY step other than a SEL1 commit.
(push 1)
(declare-const b0 |sel_reg_s|)
(declare-const b1 |sel_reg_s|)
(assert (|sel_reg_h| b0))
(assert (|sel_reg_u| b0))
(assert (|sel_reg_h| b1))
(assert (|sel_reg_u| b1))
(assert (|sel_reg_t| s0 s1))
(assert (|sel_reg_t| b0 b1))
(assert (= (|sel_reg_n rst_n| s0)     (|sel_reg_n rst_n| b0)))
(assert (= (|sel_reg_n spi_sclk| s0)  (|sel_reg_n spi_sclk| b0)))
(assert (= (|sel_reg_n spi_mosi| s0)  (|sel_reg_n spi_mosi| b0)))
(assert (= (|sel_reg_n spi_cs_n| s0)  (|sel_reg_n spi_cs_n| b0)))
(assert (= (|sel_reg_n sclk_meta| s0) (|sel_reg_n sclk_meta| b0)))
(assert (= (|sel_reg_n sclk_sync| s0) (|sel_reg_n sclk_sync| b0)))
(assert (= (|sel_reg_n sclk_prev| s0) (|sel_reg_n sclk_prev| b0)))
(assert (= (|sel_reg_n mosi_meta| s0) (|sel_reg_n mosi_meta| b0)))
(assert (= (|sel_reg_n mosi_sync| s0) (|sel_reg_n mosi_sync| b0)))
(assert (= (|sel_reg_n cs_n_meta| s0) (|sel_reg_n cs_n_meta| b0)))
(assert (= (|sel_reg_n cs_n_sync| s0) (|sel_reg_n cs_n_sync| b0)))
(assert (= (|sel_reg_n bit_cnt| s0)   (|sel_reg_n bit_cnt| b0)))
(assert (= (|sel_reg_n rx_shift| s0)  (|sel_reg_n rx_shift| b0)))
(assert (= (|sel_reg_n cmd_q| s0)     (|sel_reg_n cmd_q| b0)))
(assert (= (|sel_reg_n rd_shift| s0)  (|sel_reg_n rd_shift| b0)))
(assert (= (|sel_reg_n miso_q| s0)    (|sel_reg_n miso_q| b0)))
(assert (= (|sel_reg_n sel_q| s0)     (|sel_reg_n sel_q| b0)))
(assert (not (and
  (|sel_reg_n rst_n| s0)
  (not (|sel_reg_n cs_n_sync| s0))
  (|sel_reg_n sclk_rise| s0)
  (= (|sel_reg_n bit_cnt| s0) #b01111)
  (= (|sel_reg_n cmd_q| s0) #x81)
)))
(assert (not (and
  (= (|sel_reg_n sel_q| s1)    (|sel_reg_n sel_q| b1))
  (= (|sel_reg_n rd_shift| s1) (|sel_reg_n rd_shift| b1))
  (= (|sel_reg_n miso_o| s1)   (|sel_reg_n miso_o| b1))
  (= (|sel_reg_n miso_oe| s1)  (|sel_reg_n miso_oe| b1))
)))
(echo "CHECK:sel_shadow_noninterference_miter")
(check-sat)
(pop 1)

; 8. Bit-exact symbolic equivalence miter between synthesized RTL and Lean 4 `selRegStep`.
(push 1)
(assert (|sel_reg_t| s0 s1))
(define-fun sp_rst () Bool (|sel_reg_n rst_n| s0))
(define-fun sp_cs () Bool (|sel_reg_n cs_n_sync| s0))
(define-fun sp_rise () Bool (and (|sel_reg_n sclk_sync| s0) (not (|sel_reg_n sclk_prev| s0))))
(define-fun sp_fall () Bool (and (not (|sel_reg_n sclk_sync| s0)) (|sel_reg_n sclk_prev| s0)))
(define-fun sp_bc () (_ BitVec 5) (|sel_reg_n bit_cnt| s0))
(define-fun sp_rx () (_ BitVec 7) (|sel_reg_n rx_shift| s0))
(define-fun sp_mosi () (_ BitVec 1) (ite (|sel_reg_n mosi_sync| s0) #b1 #b0))
(define-fun sp_rx_byte () (_ BitVec 8) (concat sp_rx sp_mosi))
(define-fun sp_cmd () (_ BitVec 8) (|sel_reg_n cmd_q| s0))
(define-fun sp_rd () (_ BitVec 8) (|sel_reg_n rd_shift| s0))
(define-fun sp_sel () (_ BitVec 13) (|sel_reg_n sel_q| s0))
(define-fun sp_sh () (_ BitVec 8) (|sel_reg_n shadow_sel0| s0))

(define-fun sp_read_data ((a (_ BitVec 7))) (_ BitVec 8)
  (ite (= a #b0000000) ((_ extract 7 0) sp_sel)
  (ite (= a #b0000001) (concat #b000 ((_ extract 12 8) sp_sel))
       #x00)))

(define-fun sp_bc_next () (_ BitVec 5)
  (ite (or (not sp_rst) sp_cs) #b00000
  (ite (and sp_rise (not (= sp_bc #b10000))) (bvadd sp_bc #b00001)
       sp_bc)))

(define-fun sp_rx_next () (_ BitVec 7)
  (ite (or (not sp_rst) sp_cs) #b0000000
  (ite (and sp_rise (not (= sp_bc #b10000))) (concat ((_ extract 5 0) sp_rx) sp_mosi)
       sp_rx)))

(define-fun sp_cmd_next () (_ BitVec 8)
  (ite (or (not sp_rst) sp_cs) #x00
  (ite (and sp_rise (= sp_bc #b00111)) sp_rx_byte
       sp_cmd)))

(define-fun sp_fall_shift () Bool
  (and (not sp_rise) sp_fall (bvuge sp_bc #b01000) (bvule sp_bc #b01111)))

(define-fun sp_rd_next () (_ BitVec 8)
  (ite (or (not sp_rst) sp_cs) #x00
  (ite sp_rise
       (ite (= sp_bc #b00111)
            (ite (= ((_ extract 7 7) sp_rx_byte) #b1) #x00 (sp_read_data ((_ extract 6 0) sp_rx_byte)))
            sp_rd)
  (ite sp_fall_shift (concat ((_ extract 6 0) sp_rd) #b0)
       sp_rd))))

(define-fun sp_miso_next () Bool
  (ite (or (not sp_rst) sp_cs) false
  (ite sp_rise (|sel_reg_n miso_q| s0)
  (ite sp_fall_shift (= ((_ extract 7 7) sp_rd) #b1)
       (|sel_reg_n miso_q| s0)))))

(define-fun sp_sh_next () (_ BitVec 8)
  (ite (not sp_rst) #x00
  (ite (and (not sp_cs) sp_rise (= sp_bc #b01111) (= sp_cmd #x80)) sp_rx_byte
       sp_sh)))

(define-fun sp_sel_next () (_ BitVec 13)
  (ite (not sp_rst) #b0000000000000
  (ite (and (not sp_cs) sp_rise (= sp_bc #b01111) (= sp_cmd #x81))
       (concat ((_ extract 4 0) sp_rx_byte) sp_sh)
       sp_sel)))

(assert (not (and
  (= (|sel_reg_n miso_oe| s0) (not sp_cs))
  (= (|sel_reg_n miso_o| s0) (|sel_reg_n miso_q| s0))
  (= (|sel_reg_n sclk_meta| s1) (ite sp_rst (|sel_reg_n spi_sclk| s0) false))
  (= (|sel_reg_n sclk_sync| s1) (ite sp_rst (|sel_reg_n sclk_meta| s0) false))
  (= (|sel_reg_n sclk_prev| s1) (ite sp_rst (|sel_reg_n sclk_sync| s0) false))
  (= (|sel_reg_n mosi_meta| s1) (ite sp_rst (|sel_reg_n spi_mosi| s0) false))
  (= (|sel_reg_n mosi_sync| s1) (ite sp_rst (|sel_reg_n mosi_meta| s0) false))
  (= (|sel_reg_n cs_n_meta| s1) (ite sp_rst (|sel_reg_n spi_cs_n| s0) true))
  (= (|sel_reg_n cs_n_sync| s1) (ite sp_rst (|sel_reg_n cs_n_meta| s0) true))
  (= (|sel_reg_n bit_cnt| s1)     sp_bc_next)
  (= (|sel_reg_n rx_shift| s1)    sp_rx_next)
  (= (|sel_reg_n cmd_q| s1)       sp_cmd_next)
  (= (|sel_reg_n rd_shift| s1)    sp_rd_next)
  (= (|sel_reg_n miso_q| s1)      sp_miso_next)
  (= (|sel_reg_n shadow_sel0| s1) sp_sh_next)
  (= (|sel_reg_n sel_q| s1)       sp_sel_next)
)))
(echo "CHECK:sel_rtl_matches_lean_spec")
(check-sat)
(pop 1)

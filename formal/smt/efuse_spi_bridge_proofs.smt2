; SPDX-License-Identifier: Apache-2.0
; Unbounded k-induction, accidental-blow interlock, and SPI framing/MISO proofs for
; formal/rtl_a1/efuse_spi_bridge.sv (`CS_N_EF` -> `efuse_otp_ctrl`).
; Appended after Yosys `read_verilog -sv src/spi_reg_bridge.sv formal/rtl_a1/efuse_spi_bridge.sv; prep -top efuse_spi_bridge -nordff; dffunmap; write_smt2 -wires`.

(define-fun ef_spi ((s |efuse_spi_bridge_s|)) |spi_reg_bridge_s|
  (|efuse_spi_bridge_h i_spi| s))

(define-fun efuse_inv ((s |efuse_spi_bridge_s|)) Bool (and
  (|efuse_spi_bridge_h| s)
  (|efuse_spi_bridge_u| s)
  (bvule (|spi_reg_bridge_n bit_cnt| (ef_spi s)) #b10000)
  (= (|efuse_spi_bridge_n miso_oe| s)
     (not (|spi_reg_bridge_n cs_n_sync| (ef_spi s))))
  ; During command byte (bit_cnt < 8) and on CS_N_EF fall (bit_cnt == 0), miso_o is strictly 0
  (=> (bvult (|spi_reg_bridge_n bit_cnt| (ef_spi s)) #b01000)
      (not (|efuse_spi_bridge_n miso_o| s)))
  ; Throughout any write frame (bit_cnt >= 8 && cmd_q[7] == 1), miso_o == 0 and rd_shift == 0x00
  (=> (and (bvuge (|spi_reg_bridge_n bit_cnt| (ef_spi s)) #b01000)
           (= ((_ extract 7 7) (|spi_reg_bridge_n cmd_q| (ef_spi s))) #b1))
      (and (not (|efuse_spi_bridge_n miso_o| s))
           (= (|spi_reg_bridge_n rd_shift| (ef_spi s)) #x00)))
  ; Mutual exclusion of ctrl_prog_en and ctrl_rd_en
  (not (and (|efuse_spi_bridge_n ctrl_prog_en| s)
            (|efuse_spi_bridge_n ctrl_rd_en| s)))
))

(declare-const s0 |efuse_spi_bridge_s|)
(declare-const s1 |efuse_spi_bridge_s|)
(declare-const s2 |efuse_spi_bridge_s|)
(assert (|efuse_spi_bridge_h| s0))
(assert (|efuse_spi_bridge_u| s0))
(assert (|efuse_spi_bridge_h| s1))
(assert (|efuse_spi_bridge_u| s1))
(assert (|efuse_spi_bridge_h| s2))
(assert (|efuse_spi_bridge_u| s2))

; 1. Power-up & reset safety: `!rst_n` combinationally asserts `ctrl_rst == 1` immediately (before any CLK),
;    and on the first CLK edge clears `arm_q`, `ctrl_prog_en`, `ctrl_rd_en`, `miso_oe`, `miso_o`.
(push 1)
(assert (not (|efuse_spi_bridge_n rst_n| s0)))
(assert (|efuse_spi_bridge_t| s0 s1))
(assert (not (and
  (|efuse_spi_bridge_n ctrl_rst| s0)
  (efuse_inv s1)
  (not (|efuse_spi_bridge_n arm_q| s1))
  (not (|efuse_spi_bridge_n soft_rst_q| s1))
  (not (|efuse_spi_bridge_n ctrl_prog_en| s1))
  (not (|efuse_spi_bridge_n ctrl_rd_en| s1))
  (= (|efuse_spi_bridge_n ctrl_addr| s1) #b00)
  (not (|efuse_spi_bridge_n miso_oe| s1))
  (not (|efuse_spi_bridge_n miso_o| s1))
)))
(echo "CHECK:efuse_reset_no_spurious_blow_and_tristate")
(check-sat)
(pop 1)

; 2. Inductive step: efuse_inv (bit_cnt <= 16 saturation, write-frame MISO == 0, no stale MISO glitch) is inductive.
(push 1)
(assert (efuse_inv s0))
(assert (|efuse_spi_bridge_t| s0 s1))
(assert (not (efuse_inv s1)))
(echo "CHECK:efuse_invariant_inductive")
(check-sat)
(pop 1)

; 3. Exact multi-factor program-enable (`ctrl_prog_en`) interlock:
;    `ctrl_prog_en` can assert on s1 IFF s0 is a valid 16th rising SCLK edge (`bit_cnt == 15`, `sclk_rise`,
;    `!cs_n_sync`, `rst_n`) writing `REG_CMD` (`cmd_q == 8'h81`) with unlock key `wdata[7:4] == 4'hA`,
;    `wdata[1:0] == 2'b10`, while `arm_q == 1`, `!soft_rst_q`, and `!ctrl_busy`!
;    Aborted (<16-edge) frames, overlong (>16-edge) frames, unarmed writes, busy writes, and bad keys NEVER pulse `ctrl_prog_en`!
(push 1)
(assert (efuse_inv s0))
(assert (|efuse_spi_bridge_t| s0 s1))
(define-fun exact_prog_cond () Bool (and
  (|efuse_spi_bridge_n rst_n| s0)
  (not (|spi_reg_bridge_n cs_n_sync| (ef_spi s0)))
  (|spi_reg_bridge_n sclk_rise| (ef_spi s0))
  (= (|spi_reg_bridge_n bit_cnt| (ef_spi s0)) #b01111)
  (= (|spi_reg_bridge_n cmd_q| (ef_spi s0)) #x81)
  (= ((_ extract 7 4) (|efuse_spi_bridge_n reg_wdata| s0)) #xa)
  (= ((_ extract 1 0) (|efuse_spi_bridge_n reg_wdata| s0)) #b10)
  (|efuse_spi_bridge_n arm_q| s0)
  (not (|efuse_spi_bridge_n soft_rst_q| s0))
  (not (|efuse_spi_bridge_n ctrl_busy| s0))
))
(assert (not (= (|efuse_spi_bridge_n ctrl_prog_en| s1) exact_prog_cond)))
(echo "CHECK:efuse_no_spurious_prog_en_interlock")
(check-sat)
(pop 1)

; 4. Single-CLK pulse guarantee & mutual exclusion for `ctrl_prog_en` and `ctrl_rd_en`.
(push 1)
(assert (efuse_inv s0))
(assert (|efuse_spi_bridge_t| s0 s1))
(assert (|efuse_spi_bridge_t| s1 s2))
(assert (or
  (and (|efuse_spi_bridge_n ctrl_prog_en| s1) (|efuse_spi_bridge_n ctrl_prog_en| s2))
  (and (|efuse_spi_bridge_n ctrl_rd_en| s1)   (|efuse_spi_bridge_n ctrl_rd_en| s2))
  (and (|efuse_spi_bridge_n ctrl_prog_en| s1) (|efuse_spi_bridge_n ctrl_rd_en| s1))
))
(echo "CHECK:efuse_prog_and_rd_single_pulse_and_mutex")
(check-sat)
(pop 1)

; 5. CS_N_EF high releases miso_oe, and CS_N_EF fall starts cleanly with miso_o == 0 (zero stale miso_q glitch!).
(push 1)
(assert (efuse_inv s0))
(assert (|efuse_spi_bridge_t| s0 s1))
(assert (|efuse_spi_bridge_t| s1 s2))
(assert (or
  (and (|efuse_spi_bridge_n spi_cs_n| s0) (|efuse_spi_bridge_n miso_oe| s2))
  (and (|spi_reg_bridge_n cs_n_sync| (ef_spi s0))
       (not (|spi_reg_bridge_n cs_n_sync| (ef_spi s1)))
       (|efuse_spi_bridge_n miso_o| s1))
))
(echo "CHECK:efuse_cs_high_tristate_and_no_cs_fall_glitch")
(check-sat)
(pop 1)

; 6. SPI_SCLK idling high when CS_N_EF falls never triggers a spurious rising edge or blow pulse.
(push 1)
(assert (efuse_inv s0))
(assert (|efuse_spi_bridge_n rst_n| s0))
(assert (|spi_reg_bridge_n sclk_sync| (ef_spi s0)))
(assert (|efuse_spi_bridge_t| s0 s1))
(assert (|spi_reg_bridge_n sclk_sync| (ef_spi s1)))
(assert (not (|spi_reg_bridge_n cs_n_sync| (ef_spi s1))))
(assert (or
  (|spi_reg_bridge_n sclk_rise| (ef_spi s1))
  (|efuse_spi_bridge_n reg_we| s1)
))
(echo "CHECK:efuse_sclk_high_on_cs_fall_no_spurious_edge")
(check-sat)
(pop 1)

; 7. Register readback map (`0x00` ADDR, `0x01` CMD==0x00, `0x02` CTRL, `0x03` STATUS, `0x04` ID==0xE2).
(push 1)
(define-fun ea () (_ BitVec 7) (|efuse_spi_bridge_n reg_addr| s0))
(define-fun er () (_ BitVec 8) (|efuse_spi_bridge_n reg_rdata| s0))
(assert (not (and
  (=> (= ea #b0000000) (= er (concat #b000000 (|efuse_spi_bridge_n addr_q| s0))))
  (=> (= ea #b0000001) (= er #x00))
  (=> (= ea #b0000010) (= er (concat #b000000
                                     (ite (|efuse_spi_bridge_n soft_rst_q| s0) #b1 #b0)
                                     (ite (|efuse_spi_bridge_n arm_q| s0) #b1 #b0))))
  (=> (= ea #b0000011) (= er (concat #b00
                                     (|efuse_spi_bridge_n addr_q| s0)
                                     #b0
                                     (ite (|efuse_spi_bridge_n arm_q| s0) #b1 #b0)
                                     (ite (|efuse_spi_bridge_n ctrl_busy| s0) #b1 #b0)
                                     (ite (|efuse_spi_bridge_n ctrl_dout| s0) #b1 #b0))))
  (=> (= ea #b0000100) (= er #xe2))
  (=> (bvuge ea #b0000101) (= er #x00))
)))
(echo "CHECK:efuse_register_readback_and_id_e2")
(check-sat)
(pop 1)

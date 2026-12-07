; SPDX-License-Identifier: Apache-2.0
; Unbounded k-induction & framing protocol proofs for src/spi_reg_bridge.sv.
; Appended after Yosys `read_verilog -sv src/spi_reg_bridge.sv; prep -top spi_reg_bridge -nordff; dffunmap; write_smt2 -wires`.

(define-fun bridge_inv ((s |spi_reg_bridge_s|)) Bool (and
  (|spi_reg_bridge_h| s)
  (|spi_reg_bridge_u| s)
  (bvule (|spi_reg_bridge_n bit_cnt| s) #b10000)
  (= (|spi_reg_bridge_n miso_oe| s) (not (|spi_reg_bridge_n cs_n_sync| s)))
  (=> (bvult (|spi_reg_bridge_n bit_cnt| s) #b01000)
      (not (|spi_reg_bridge_n miso_o| s)))
  (=> (and (bvuge (|spi_reg_bridge_n bit_cnt| s) #b01000)
           (= ((_ extract 7 7) (|spi_reg_bridge_n cmd_q| s)) #b1))
      (and (not (|spi_reg_bridge_n miso_o| s))
           (= (|spi_reg_bridge_n rd_shift| s) #x00)))
))

(declare-const s0 |spi_reg_bridge_s|)
(declare-const s1 |spi_reg_bridge_s|)
(declare-const s2 |spi_reg_bridge_s|)
(assert (|spi_reg_bridge_h| s0))
(assert (|spi_reg_bridge_u| s0))
(assert (|spi_reg_bridge_h| s1))
(assert (|spi_reg_bridge_u| s1))
(assert (|spi_reg_bridge_h| s2))
(assert (|spi_reg_bridge_u| s2))

; 1. Base case: synchronous reset clears frame state, suppresses reg_we, and releases MISO.
(push 1)
(assert (not (|spi_reg_bridge_n rst_n| s0)))
(assert (|spi_reg_bridge_t| s0 s1))
(assert (not (and
  (bridge_inv s1)
  (= (|spi_reg_bridge_n bit_cnt| s1) #b00000)
  (|spi_reg_bridge_n cs_n_sync| s1)
  (not (|spi_reg_bridge_n miso_oe| s1))
  (not (|spi_reg_bridge_n miso_o| s1))
  (not (|spi_reg_bridge_n reg_we| s1))
)))
(echo "CHECK:bridge_reset_establishes_invariant")
(check-sat)
(pop 1)

; 2. Inductive step: bridge_inv (bit_cnt <= 16 saturation and write-frame miso_o == 0) is inductive.
(push 1)
(assert (bridge_inv s0))
(assert (|spi_reg_bridge_t| s0 s1))
(assert (not (bridge_inv s1)))
(echo "CHECK:bridge_invariant_inductive")
(check-sat)
(pop 1)

; 3. reg_we asserts ONLY on 16th rising edge of a write frame and is a strict single-CLK pulse.
(push 1)
(assert (bridge_inv s0))
(assert (|spi_reg_bridge_t| s0 s1))
(assert (not (and
  (= (|spi_reg_bridge_n reg_we| s0)
     (and (not (|spi_reg_bridge_n cs_n_sync| s0))
          (|spi_reg_bridge_n sclk_rise| s0)
          (= (|spi_reg_bridge_n bit_cnt| s0) #b01111)
          (= ((_ extract 7 7) (|spi_reg_bridge_n cmd_q| s0)) #b1)))
  (=> (|spi_reg_bridge_n reg_we| s0)
      (not (|spi_reg_bridge_n reg_we| s1)))
)))
(echo "CHECK:bridge_reg_we_exact_16th_edge_and_single_pulse")
(check-sat)
(pop 1)

; 4. CS_N high unconditionally drops miso_oe to 0.
(push 1)
(assert (|spi_reg_bridge_t| s0 s1))
(assert (|spi_reg_bridge_t| s1 s2))
(assert (or
  (and (|spi_reg_bridge_n cs_n_sync| s0) (|spi_reg_bridge_n miso_oe| s0))
  (and (|spi_reg_bridge_n spi_cs_n| s0) (|spi_reg_bridge_n miso_oe| s2))
))
(echo "CHECK:bridge_cs_high_forces_miso_tristate")
(check-sat)
(pop 1)

; 5. Read frame captures reg_rdata at exact command address on 8th rising edge.
(push 1)
(assert (bridge_inv s0))
(assert (|spi_reg_bridge_n rst_n| s0))
(assert (not (|spi_reg_bridge_n cs_n_sync| s0)))
(assert (|spi_reg_bridge_n sclk_rise| s0))
(assert (= (|spi_reg_bridge_n bit_cnt| s0) #b00111))
(assert (= ((_ extract 7 7) (|spi_reg_bridge_n rx_byte| s0)) #b0))
(assert (|spi_reg_bridge_t| s0 s1))
(assert (not (and
  (= (|spi_reg_bridge_n reg_addr| s0) ((_ extract 6 0) (|spi_reg_bridge_n rx_byte| s0)))
  (= (|spi_reg_bridge_n rd_shift| s1) (|spi_reg_bridge_n reg_rdata| s0))
  (not (|spi_reg_bridge_n reg_we| s0))
)))
(echo "CHECK:bridge_read_captures_exact_addr_on_8th_edge")
(check-sat)
(pop 1)

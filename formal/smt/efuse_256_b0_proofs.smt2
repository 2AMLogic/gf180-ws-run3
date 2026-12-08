; SPDX-License-Identifier: Apache-2.0
; Unbounded k-induction, 256-bit `{row[4:0], col[2:0]}` bijection & strict one-hot,
; unlock/arm one-shot program interlock, and 0-cycle `SOFT_RST` abort proofs for
; Slot B `efuse_256_b0_top` (`formal/rtl_b0/slot_b_models.sv`).

(define-fun onehot32 ((v (_ BitVec 32))) Bool (and
  (not (= v (_ bv0 32)))
  (= (bvand v (bvsub v (_ bv1 32))) (_ bv0 32))
))

(define-fun onehot8 ((v (_ BitVec 8))) Bool (and
  (not (= v #x00))
  (= (bvand v (bvsub v #x01)) #x00)
))

(define-fun ef256_inv ((s |efuse_256_b0_top_s|)) Bool (and
  (|efuse_256_b0_top_h| s)
  (|efuse_256_b0_top_u| s)
  (bvule (|spi_reg_bridge_n bit_cnt| (|efuse_spi_bridge_b0_h i_spi| (|efuse_256_b0_top_h u_bridge| s))) (_ bv16 5))
  (=> (or (|efuse_256_b0_top_n ctrl_prog_en| s) (|efuse_256_b0_top_n ctrl_rd_en| s))
      (= (|spi_reg_bridge_n bit_cnt| (|efuse_spi_bridge_b0_h i_spi| (|efuse_256_b0_top_h u_bridge| s))) (_ bv16 5)))
  (not (and (|efuse_256_b0_top_n ctrl_prog_en| s) (|efuse_256_b0_top_n ctrl_rd_en| s)))
  (not (and (|efuse_256_b0_top_n prog_strobe| s) (|efuse_256_b0_top_n sense_en| s)))
  (=> (|efuse_otp_ctrl_b0_n armed| (|efuse_256_b0_top_h u_ctrl| s))
      (|efuse_otp_ctrl_b0_n released| (|efuse_256_b0_top_h u_ctrl| s)))
  (=> (= (|efuse_otp_ctrl_b0_n state| (|efuse_256_b0_top_h u_ctrl| s)) #b00)
      (and (= (|efuse_otp_ctrl_b0_n row_q| (|efuse_256_b0_top_h u_ctrl| s)) (_ bv0 32))
           (= (|efuse_otp_ctrl_b0_n col_q| (|efuse_256_b0_top_h u_ctrl| s)) #x00)
           (not (|efuse_otp_ctrl_b0_n prog_q| (|efuse_256_b0_top_h u_ctrl| s)))
           (not (|efuse_otp_ctrl_b0_n sense_q| (|efuse_256_b0_top_h u_ctrl| s)))))
  (=> (not (= (|efuse_otp_ctrl_b0_n state| (|efuse_256_b0_top_h u_ctrl| s)) #b00))
      (and (onehot32 (|efuse_otp_ctrl_b0_n row_q| (|efuse_256_b0_top_h u_ctrl| s)))
           (onehot8  (|efuse_otp_ctrl_b0_n col_q| (|efuse_256_b0_top_h u_ctrl| s)))))
  (=> (|efuse_otp_ctrl_b0_n prog_q| (|efuse_256_b0_top_h u_ctrl| s))
      (= (|efuse_otp_ctrl_b0_n state| (|efuse_256_b0_top_h u_ctrl| s)) #b10))
  (=> (|efuse_otp_ctrl_b0_n sense_q| (|efuse_256_b0_top_h u_ctrl| s))
      (= (|efuse_otp_ctrl_b0_n state| (|efuse_256_b0_top_h u_ctrl| s)) #b11))
))

(declare-const s0 |efuse_256_b0_top_s|)
(declare-const s1 |efuse_256_b0_top_s|)
(assert (|efuse_256_b0_top_h| s0))
(assert (|efuse_256_b0_top_u| s0))
(assert (|efuse_256_b0_top_h| s1))
(assert (|efuse_256_b0_top_u| s1))

; 1. Reset Safety & `0xEB` (`256`-Bit `32x8`) Signature Proof:
(push 1)
(assert (not (|efuse_256_b0_top_n rst_n| s0)))
(assert (|efuse_256_b0_top_t| s0 s1))
(assert (not (and
  (ef256_inv s1)
  (not (|efuse_256_b0_top_n prog_strobe| s0))
  (= (|efuse_256_b0_top_n row_sel| s0) (_ bv0 32))
  (= (|efuse_256_b0_top_n col_sel| s0) #x00)
  (not (|efuse_256_b0_top_n prog_strobe| s1))
  (= (|efuse_256_b0_top_n row_sel| s1) (_ bv0 32))
  (= (|efuse_256_b0_top_n col_sel| s1) #x00)
  (not (|efuse_spi_bridge_b0_n arm_q| (|efuse_256_b0_top_h u_bridge| s1)))
  (=> (= (|efuse_spi_bridge_b0_n reg_addr| (|efuse_256_b0_top_h u_bridge| s1)) (_ bv4 7))
      (= (|efuse_spi_bridge_b0_n reg_rdata| (|efuse_256_b0_top_h u_bridge| s1)) #xEB))
)))
(echo "CHECK:efuse_b0_reset_and_id_0xeb")
(check-sat)
(pop 1)

; 2. `{row[4:0], col[2:0]}` 256-Address Bijectivity & Strict One-Hot Decode Proof:
;    For all `probe_addr_a, probe_addr_b in 0..255`:
;      - `probe_row_a[31:0]` and `probe_col_a[7:0]` are strictly one-hot.
;      - `(probe_row_a == probe_row_b && probe_col_a == probe_col_b) <=> (probe_addr_a == probe_addr_b)`.
(push 1)
(assert (not (and
  (onehot32 (|efuse_256_b0_top_n probe_row_a| s0))
  (onehot8  (|efuse_256_b0_top_n probe_col_a| s0))
  (= (and (= (|efuse_256_b0_top_n probe_row_a| s0) (|efuse_256_b0_top_n probe_row_b| s0))
          (= (|efuse_256_b0_top_n probe_col_a| s0) (|efuse_256_b0_top_n probe_col_b| s0)))
     (= (|efuse_256_b0_top_n probe_addr_a| s0) (|efuse_256_b0_top_n probe_addr_b| s0)))
)))
(echo "CHECK:efuse_b0_256_row5_col3_bijection_and_strict_onehot")
(check-sat)
(pop 1)

; 3. Unbounded 1-Step k-Induction Proof of `ef256_inv` (Active `row_sel`/`col_sel` Always Strictly One-Hot):
(push 1)
(assert (ef256_inv s0))
(assert (|efuse_256_b0_top_t| s0 s1))
(assert (not (and
  (ef256_inv s1)
  (=> (not (= (|efuse_256_b0_top_n row_sel| s1) (_ bv0 32)))
      (and (onehot32 (|efuse_256_b0_top_n row_sel| s1))
           (onehot8  (|efuse_256_b0_top_n col_sel| s1))))
)))
(echo "CHECK:efuse_b0_invariant_inductive")
(check-sat)
(pop 1)

; 4. Multi-Factor `0xA2` + `ARM` + 2-Cycle Post-Reset `armed` One-Shot Program Interlock Proof:
;    - `ctrl_prog_en(s1)` asserts ONLY if `s0` had `rst_n && reg_we && reg_addr == 0x01 &&
;      reg_wdata[7:4] == 4'hA && reg_wdata[1:0] == 2'b10 && arm_q && !ctrl_busy && !soft_rst_q`.
;    - `ctrl_prog_en` is strictly a 1-`CLK` pulse (`!(ctrl_prog_en(s0) && ctrl_prog_en(s1))`).
;    - `u_ctrl` never enters `S_SEL` (`state == 2'd1`) unless `armed == 1` and `prog_en && !prog_prev`.
(push 1)
(assert (ef256_inv s0))
(assert (|efuse_256_b0_top_t| s0 s1))
(assert (not (and
  (not (and (|efuse_256_b0_top_n ctrl_prog_en| s0) (|efuse_256_b0_top_n ctrl_prog_en| s1)))
  (=> (|efuse_256_b0_top_n ctrl_prog_en| s1)
      (and (|efuse_256_b0_top_n rst_n| s0)
           (|efuse_spi_bridge_b0_n reg_we| (|efuse_256_b0_top_h u_bridge| s0))
           (= (|efuse_spi_bridge_b0_n reg_addr| (|efuse_256_b0_top_h u_bridge| s0)) (_ bv1 7))
           (= ((_ extract 7 4) (|efuse_spi_bridge_b0_n reg_wdata| (|efuse_256_b0_top_h u_bridge| s0))) #xA)
           (= ((_ extract 1 0) (|efuse_spi_bridge_b0_n reg_wdata| (|efuse_256_b0_top_h u_bridge| s0))) #b10)
           (|efuse_spi_bridge_b0_n arm_q| (|efuse_256_b0_top_h u_bridge| s0))
           (not (|efuse_256_b0_top_n ctrl_busy| s0))
           (not (|efuse_spi_bridge_b0_n soft_rst_q| (|efuse_256_b0_top_h u_bridge| s0)))))
  (=> (and (= (|efuse_otp_ctrl_b0_n state| (|efuse_256_b0_top_h u_ctrl| s0)) #b00)
           (= (|efuse_otp_ctrl_b0_n state| (|efuse_256_b0_top_h u_ctrl| s1)) #b01))
      (and (|efuse_otp_ctrl_b0_n armed| (|efuse_256_b0_top_h u_ctrl| s0))
           (|efuse_256_b0_top_n ctrl_prog_en| s0)
           (not (|efuse_otp_ctrl_b0_n prog_prev| (|efuse_256_b0_top_h u_ctrl| s0)))))
)))
(echo "CHECK:efuse_b0_unlock_arm_2cycle_oneshot_program_safety")
(check-sat)
(pop 1)

; 5. Soft-Reset (`CTRL.SOFT_RST = 1`) Immediate 0-Cycle Program Abort Proof:
;    Whenever `soft_rst_q == 1` (or `!rst_n`), `ctrl_rst == 1` combinatorially forces
;    `prog_strobe == 0`, `row_sel == 32'd0`, `col_sel == 8'd0`, `sense_en == 0`, and `ctrl_busy == 0`
;    immediately in the SAME cycle `s0` AND resets `u_ctrl` state to `S_IDLE` on `s1`!
(push 1)
(assert (ef256_inv s0))
(assert (|efuse_256_b0_top_t| s0 s1))
(assert (|efuse_spi_bridge_b0_n soft_rst_q| (|efuse_256_b0_top_h u_bridge| s0)))
(assert (not (and
  (|efuse_256_b0_top_n ctrl_rst| s0)
  (not (|efuse_256_b0_top_n prog_strobe| s0))
  (= (|efuse_256_b0_top_n row_sel| s0) (_ bv0 32))
  (= (|efuse_256_b0_top_n col_sel| s0) #x00)
  (not (|efuse_256_b0_top_n sense_en| s0))
  (not (|efuse_256_b0_top_n ctrl_busy| s0))
  (= (|efuse_otp_ctrl_b0_n state| (|efuse_256_b0_top_h u_ctrl| s1)) #b00)
)))
(echo "CHECK:efuse_b0_soft_rst_immediate_0cycle_abort")
(check-sat)
(pop 1)

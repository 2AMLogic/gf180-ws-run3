; SPDX-License-Identifier: Apache-2.0
; Multi-clock / async-reset (`clk2fflogic`) proofs for Slot B `yield_mismatch_ctrl_b0`
; (`formal/rtl_b0/slot_b_models.sv`).

(declare-const s0 |yield_mismatch_ctrl_b0_s|)
(declare-const s1 |yield_mismatch_ctrl_b0_s|)
(declare-const s2 |yield_mismatch_ctrl_b0_s|)
(assert (|yield_mismatch_ctrl_b0_h| s0))
(assert (|yield_mismatch_ctrl_b0_u| s0))
(assert (|yield_mismatch_ctrl_b0_h| s1))
(assert (|yield_mismatch_ctrl_b0_u| s1))
(assert (|yield_mismatch_ctrl_b0_h| s2))
(assert (|yield_mismatch_ctrl_b0_u| s2))

; 1. Asynchronous `RST_N == 0` or Mid-Cycle `MEAS_EN == 0` Immediate Clear Proof:
;    Without requiring ANY `CLK` transition (`CLK(s0) == CLK(s1)`), asserting `!RST_N`
;    or `!MEAS_EN` clears `kelv_en_o == 0` and opens all 134 Kelvin DUT switches immediately!
(push 1)
(assert (|yield_mismatch_ctrl_b0_t| s0 s1))
(assert (or
  (and (not (|yield_mismatch_ctrl_b0_n RST_N| s0))
       (not (|yield_mismatch_ctrl_b0_n RST_N| s1))
       (or (|yield_mismatch_ctrl_b0_n kelv_en_o| s1)
           (not (= (|yield_mismatch_ctrl_b0_n addr_q_o| s1) (_ bv0 10)))
           (not (= (|yield_mismatch_ctrl_b0_n dut_sw_gate_o| s1) (_ bv0 134)))
           (not (= (|yield_mismatch_ctrl_b0_n ro_en_ch_o| s1) #x00))
           (|yield_mismatch_ctrl_b0_n READY| s1)
           (|yield_mismatch_ctrl_b0_n RO_OUT| s1)))
  (and (not (|yield_mismatch_ctrl_b0_n MEAS_EN| s0))
       (not (|yield_mismatch_ctrl_b0_n MEAS_EN| s1))
       (or (|yield_mismatch_ctrl_b0_n kelv_en_o| s1)
           (not (= (|yield_mismatch_ctrl_b0_n dut_sw_gate_o| s1) (_ bv0 134)))))
))
(echo "CHECK:yield_b0_async_rst_and_midcycle_meas_en_clear")
(check-sat)
(pop 1)

; 2. `1,024`-Address Pairwise Mutual Exclusion Across All 134 Kelvin Switches & 8 RO Enables:
;    `(v & (v - 1)) == 0` proves at most ONE bit of `dut_sw_gate_o[133:0]` AND at most ONE bit
;    of `ro_en_ch_o[7:0]` can EVER assert simultaneously in any state!
(push 1)
(assert (or
  (not (= (bvand (|yield_mismatch_ctrl_b0_n dut_sw_gate_o| s0)
                 (bvsub (|yield_mismatch_ctrl_b0_n dut_sw_gate_o| s0) (_ bv1 134)))
          (_ bv0 134)))
  (not (= (bvand (|yield_mismatch_ctrl_b0_n ro_en_ch_o| s0)
                 (bvsub (|yield_mismatch_ctrl_b0_n ro_en_ch_o| s0) #x01))
          #x00))
))
(echo "CHECK:yield_b0_1024_addr_kelv134_and_ro8_onehot_mutex")
(check-sat)
(pop 1)

; 3. Mandatory 1-`CLK` Break-Before-Make Blanking Cycle Across All `1,024 x 1,023` `ADDR` Transitions:
;    Note: under Yosys `clk2fflogic`, a rising clock edge sampled at `s0 -> s1` (`CLK(s0)=0, CLK(s1)=1`)
;    propagates registered FF `Q` outputs on `s1 -> s2` (`CLK(s2)=1`, keeping `RST_N`/`MEAS_EN` stable
;    or arbitrary). Whenever `ADDR(s0) != addr_q_o(s0)` on a rising `CLK` edge (`CLK(s0)=0 -> CLK(s1)=1`),
;    `kelv_en_o(s2) == 0` and ALL 134 Kelvin switches `dut_sw_gate_o(s2) == 0`!
(push 1)
(assert (|yield_mismatch_ctrl_b0_t| s0 s1))
(assert (|yield_mismatch_ctrl_b0_t| s1 s2))
(assert (not (|yield_mismatch_ctrl_b0_n CLK| s0)))
(assert (|yield_mismatch_ctrl_b0_n CLK| s1))
(assert (|yield_mismatch_ctrl_b0_n CLK| s2))
(assert (not (= (|yield_mismatch_ctrl_b0_n ADDR| s0) (|yield_mismatch_ctrl_b0_n addr_q_o| s0))))
(assert (= (|yield_mismatch_ctrl_b0_n ADDR| s1) (|yield_mismatch_ctrl_b0_n ADDR| s0)))
(assert (or
  (|yield_mismatch_ctrl_b0_n kelv_en_o| s2)
  (not (= (|yield_mismatch_ctrl_b0_n dut_sw_gate_o| s2) (_ bv0 134)))
))
(echo "CHECK:yield_b0_1clk_break_before_make_on_addr_transition")
(check-sat)
(pop 1)

; 4. `RO_READ` Output Gating & Unpopulated Address Blocking:
;    - `!RO_READ` or `!RO_EN` forces `RO_OUT == 0` unconditionally.
;    - After a rising `CLK` edge from an unpopulated `addr_q_o(s0)` (`!valid_kelv_gate_o(s0)`),
;      `kelv_en_o(s2) == 0` and `dut_sw_gate_o(s2) == 0` (and if `ADDR(s2)` is not in `480..487`,
;      `READY(s2) == 0`).
(push 1)
(assert (|yield_mismatch_ctrl_b0_t| s0 s1))
(assert (|yield_mismatch_ctrl_b0_t| s1 s2))
(assert (or
  (and (or (not (|yield_mismatch_ctrl_b0_n RO_READ| s0))
           (not (|yield_mismatch_ctrl_b0_n RO_EN| s0)))
       (|yield_mismatch_ctrl_b0_n RO_OUT| s0))
  (and (not (|yield_mismatch_ctrl_b0_n CLK| s0))
       (|yield_mismatch_ctrl_b0_n CLK| s1)
       (|yield_mismatch_ctrl_b0_n CLK| s2)
       (not (|yield_mismatch_ctrl_b0_n valid_kelv_gate_o| s0))
       (or (|yield_mismatch_ctrl_b0_n kelv_en_o| s2)
           (not (= (|yield_mismatch_ctrl_b0_n dut_sw_gate_o| s2) (_ bv0 134)))
           (and (not (and (bvuge (|yield_mismatch_ctrl_b0_n ADDR| s2) (_ bv480 10))
                          (bvule (|yield_mismatch_ctrl_b0_n ADDR| s2) (_ bv487 10))))
                (|yield_mismatch_ctrl_b0_n READY| s2))))
))
(echo "CHECK:yield_b0_ro_read_gate_and_unpopulated_silence")
(check-sat)
(pop 1)

; 5. Gate-Level vs Behavioral `valid_kelv` Exact Characterization Across All `1,024` Addresses:
;    Proves `valid_kelv_gate_o == valid_kelv_behav_o` for every `addr_q` outside `{254, 255, 510, 511}`,
;    and `valid_kelv_gate_o` maps CAL-OPEN / CAL-SHORT strictly to `254` and `255`!
(push 1)
(assert (not (and
  (=> (and (not (= (|yield_mismatch_ctrl_b0_n addr_q_o| s0) (_ bv254 10)))
           (not (= (|yield_mismatch_ctrl_b0_n addr_q_o| s0) (_ bv255 10)))
           (not (= (|yield_mismatch_ctrl_b0_n addr_q_o| s0) (_ bv510 10)))
           (not (= (|yield_mismatch_ctrl_b0_n addr_q_o| s0) (_ bv511 10))))
      (= (|yield_mismatch_ctrl_b0_n valid_kelv_gate_o| s0)
         (|yield_mismatch_ctrl_b0_n valid_kelv_behav_o| s0)))
  (=> (or (= (|yield_mismatch_ctrl_b0_n addr_q_o| s0) (_ bv254 10))
          (= (|yield_mismatch_ctrl_b0_n addr_q_o| s0) (_ bv255 10)))
      (and (|yield_mismatch_ctrl_b0_n valid_kelv_gate_o| s0)
           (not (|yield_mismatch_ctrl_b0_n valid_kelv_behav_o| s0))))
  (=> (or (= (|yield_mismatch_ctrl_b0_n addr_q_o| s0) (_ bv510 10))
          (= (|yield_mismatch_ctrl_b0_n addr_q_o| s0) (_ bv511 10)))
      (and (not (|yield_mismatch_ctrl_b0_n valid_kelv_gate_o| s0))
           (|yield_mismatch_ctrl_b0_n valid_kelv_behav_o| s0)))
)))
(echo "CHECK:yield_b0_gate_vs_behav_1020_equiv_and_254_255_cal_map")
(check-sat)
(pop 1)

; 6. Post-Fix (`B.0-r4`) Unconditional `1,024 / 1,024` Gate-to-Behavioral Equivalence Proof:
;    With the 1-wire `hi89_1 = addr_q[8] & ~addr_q[9]` gate on `Xgu_31`, `valid_kelv_gate_fixed_o`
;    equals `valid_kelv_behav_o` AND all 134 physical Kelvin switch enables `dut_sw_gate_fixed_o[133:0]`
;    equal `dut_sw_behav_o[133:0]` bit-for-bit across ALL `1,024` 10-bit addresses!
(push 1)
(assert (not (and
  (= (|yield_mismatch_ctrl_b0_n valid_kelv_gate_fixed_o| s0)
     (|yield_mismatch_ctrl_b0_n valid_kelv_behav_o| s0))
  (= (|yield_mismatch_ctrl_b0_n dut_sw_gate_fixed_o| s0)
     (|yield_mismatch_ctrl_b0_n dut_sw_behav_o| s0))
)))
(echo "CHECK:yield_b0_fixed_gate_1024_unconditional_behav_equiv")
(check-sat)
(pop 1)

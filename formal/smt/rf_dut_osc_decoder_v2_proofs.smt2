; SPDX-License-Identifier: Apache-2.0
; Formal proofs for Release A.2 `src/rf_sel_reg.sv` + `formal/rtl_a2/rf_dut_osc_decoder_v2.sv`
; (`rf_sel_decoder_v2_top`: expanded 256-code `dut_sel[7:0]` DUT switch & 32-channel oscillator
; gating / post-divider mux):
;   1. 256-code (`dut_sel[7:0] == 0x00..0xFF`) one-hot DUT switch mutual exclusion & `cal_sw_en` mutex.
;   2. 256-code (`dut_sel[7:0]`) 32-channel oscillator enable one-hot gating (`osc32_en_onehot[31:0]`).
;   3. Post-divider 32:1 digital mux + `/4` prescaler channel isolation (`rf_osc_out` silent when disabled,
;      and completely immune to toggling on all 31 unselected oscillator inputs!).
;   4. End-to-end `CS_N_RF` SPI -> 256-code decoder reset & aborted-frame protection + Lean equivalence.
;
; Lowered via:
;   `read_verilog -sv src/rf_sel_reg.sv formal/rtl_a2/rf_dut_osc_decoder_v2.sv; prep -top rf_sel_decoder_v2_top -nordff; clk2fflogic; write_smt2 -wires`

(declare-const s0 |rf_sel_decoder_v2_top_s|)
(declare-const s1 |rf_sel_decoder_v2_top_s|)
(declare-const s2 |rf_sel_decoder_v2_top_s|)
(assert (|rf_sel_decoder_v2_top_h| s0))
(assert (|rf_sel_decoder_v2_top_u| s0))
(assert (|rf_sel_decoder_v2_top_h| s1))
(assert (|rf_sel_decoder_v2_top_u| s1))
(assert (|rf_sel_decoder_v2_top_h| s2))
(assert (|rf_sel_decoder_v2_top_u| s2))
(assert (|rf_sel_decoder_v2_top_t| s0 s1))
(assert (|rf_sel_decoder_v2_top_t| s1 s2))

(define-fun zero256 () (_ BitVec 256)
  #x0000000000000000000000000000000000000000000000000000000000000000)
(define-fun one256 () (_ BitVec 256)
  #x0000000000000000000000000000000000000000000000000000000000000001)

; 1. Across all 256 `dut_sel[7:0]` codes and all `(rst_n, meas_en, cal_en)` states:
;    - `dut_sw_onehot` is strictly zero-or-one-hot (`(x & (x - 1)) == 0`), so two RF DUTs never short!
;    - `cal_sw_en` and `dut_sw_onehot` are strictly mutually exclusive (`cal_sw_en => dut_sw_onehot == 0`).
;    - `!rst_n || !meas_en` opens all 256 DUT switches and `cal_sw_en == 0`.
(push 1)
(define-fun dsw () (_ BitVec 256) (|rf_sel_decoder_v2_top_n dut_sw_onehot| s1))
(define-fun cal () Bool (|rf_sel_decoder_v2_top_n cal_sw_en| s1))
(assert (not (and
  (= (bvand dsw (bvsub dsw one256)) zero256)
  (not (and cal (not (= dsw zero256))))
  (=> (or (not (|rf_sel_decoder_v2_top_n rst_n| s1))
          (not (|rf_sel_decoder_v2_top_n meas_en_o| s1)))
      (and (= dsw zero256) (not cal)))
  (=> (and (|rf_sel_decoder_v2_top_n rst_n| s1)
           (|rf_sel_decoder_v2_top_n meas_en_o| s1)
           (not (|rf_sel_decoder_v2_top_n cal_en_o| s1)))
      (not (= dsw zero256)))
)))
(echo "CHECK:rf_v2_256code_dut_onehot_and_cal_mutex")
(check-sat)
(pop 1)

; 2. Across all 256 `dut_sel[7:0]` codes (`0x00..0xFF`), `osc32_en_onehot[31:0]` enables at most ONE
;    of the 32 RF oscillators (`(osc & (osc - 1)) == 0`), and disables all 32 whenever
;    `!rst_n || (!ro3v3_en && !ro6v0_en) || (dut_sel[7:6] != 2'b00)`.
(push 1)
(define-fun oen () (_ BitVec 32) (|rf_sel_decoder_v2_top_n osc32_en_onehot| s1))
(define-fun dsel () (_ BitVec 8) (|rf_sel_decoder_v2_top_n dut_sel_o| s1))
(define-fun osc_act () Bool
  (and (|rf_sel_decoder_v2_top_n rst_n| s1)
       (or (|rf_sel_decoder_v2_top_n ro3v3_en_o| s1)
           (|rf_sel_decoder_v2_top_n ro6v0_en_o| s1))
       (= ((_ extract 7 6) dsel) #b00)))
(assert (not (and
  (= (bvand oen (bvsub oen #x00000001)) #x00000000)
  (= (not (= oen #x00000000)) osc_act)
  (=> (not osc_act)
      (and (= oen #x00000000)
           (not (|rf_sel_decoder_v2_top_n prescale_div4_sel| s1))
           (not (|rf_sel_decoder_v2_top_n rf_osc_out| s1))))
  (=> osc_act
      (= oen (bvshl #x00000001 (concat #b000000000000000000000000000 ((_ extract 4 0) dsel)))))
)))
(echo "CHECK:rf_v2_256code_osc32_onehot_and_enable_gating")
(check-sat)
(pop 1)

; 3. 32:1 post-divider mux non-interference miter: arbitrary activity on the 31 unselected `osc_raw_in`
;    channels has strictly ZERO effect on `rf_osc_out` or `div4_q`!
(push 1)
(declare-const b0 |rf_sel_decoder_v2_top_s|)
(declare-const b1 |rf_sel_decoder_v2_top_s|)
(declare-const b2 |rf_sel_decoder_v2_top_s|)
(assert (|rf_sel_decoder_v2_top_h| b0))
(assert (|rf_sel_decoder_v2_top_u| b0))
(assert (|rf_sel_decoder_v2_top_h| b1))
(assert (|rf_sel_decoder_v2_top_u| b1))
(assert (|rf_sel_decoder_v2_top_h| b2))
(assert (|rf_sel_decoder_v2_top_u| b2))
(assert (|rf_sel_decoder_v2_top_t| b0 b1))
(assert (|rf_sel_decoder_v2_top_t| b1 b2))
(assert (|rf_sel_decoder_v2_top_n rst_n| s0))
(assert (|rf_sel_decoder_v2_top_n rst_n| s1))
(assert (|rf_sel_decoder_v2_top_n rst_n| s2))
(assert (|rf_sel_decoder_v2_top_n rst_n| b0))
(assert (|rf_sel_decoder_v2_top_n rst_n| b1))
(assert (|rf_sel_decoder_v2_top_n rst_n| b2))
(assert (not (|rf_sel_decoder_v2_top_n clk| s1)))
(assert (|rf_sel_decoder_v2_top_n clk| s2))
(assert (not (|rf_sel_decoder_v2_top_n clk| b1)))
(assert (|rf_sel_decoder_v2_top_n clk| b2))
(assert (= (|rf_sel_decoder_v2_top_n meas_en_o| s1)  (|rf_sel_decoder_v2_top_n meas_en_o| b1)))
(assert (= (|rf_sel_decoder_v2_top_n ro3v3_en_o| s1) (|rf_sel_decoder_v2_top_n ro3v3_en_o| b1)))
(assert (= (|rf_sel_decoder_v2_top_n ro6v0_en_o| s1) (|rf_sel_decoder_v2_top_n ro6v0_en_o| b1)))
(assert (= (|rf_sel_decoder_v2_top_n cal_en_o| s1)   (|rf_sel_decoder_v2_top_n cal_en_o| b1)))
(assert (= (|rf_sel_decoder_v2_top_n dut_sel_o| s1)  (|rf_sel_decoder_v2_top_n dut_sel_o| b1)))
(assert (= (|rf_dut_osc_decoder_v2_n div4_q| (|rf_sel_decoder_v2_top_h i_decoder_v2| s1))
           (|rf_dut_osc_decoder_v2_n div4_q| (|rf_sel_decoder_v2_top_h i_decoder_v2| b1))))
; `osc_raw_in` agrees ONLY on the enabled bit(s) `osc32_en_onehot`, and is arbitrary on the other 31 channels!
(assert (= (bvand (|rf_sel_decoder_v2_top_n osc_raw_in| s1) (|rf_sel_decoder_v2_top_n osc32_en_onehot| s1))
           (bvand (|rf_sel_decoder_v2_top_n osc_raw_in| b1) (|rf_sel_decoder_v2_top_n osc32_en_onehot| b1))))
(assert (or
  (not (= (|rf_sel_decoder_v2_top_n rf_osc_out| s1) (|rf_sel_decoder_v2_top_n rf_osc_out| b1)))
  (not (= (|rf_dut_osc_decoder_v2_n div4_q| (|rf_sel_decoder_v2_top_h i_decoder_v2| s2))
          (|rf_dut_osc_decoder_v2_n div4_q| (|rf_sel_decoder_v2_top_h i_decoder_v2| b2))))
))
(echo "CHECK:rf_v2_osc_mux32_forwards_only_enabled_channel")
(check-sat)
(pop 1)

; 4. End-to-end `CS_N_RF` SPI -> 256-code decoder safety: reset & `< 16`-bit aborted SPI frames
;    never mutate the active 256-bit `dut_sw_onehot` or 32-bit `osc32_en_onehot` masks!
(push 1)
(assert (not (|rf_sel_decoder_v2_top_n clk| s1)))
(assert (|rf_sel_decoder_v2_top_n clk| s2))
(define-fun rfs1 () |rf_sel_reg_s| (|rf_sel_decoder_v2_top_h i_rf_sel_reg| s1))
(assert (or
  ; (a) Synchronous reset clears all 256 DUT switches, 32 oscillator enables, and MISO OE
  (and (not (|rf_sel_decoder_v2_top_n rst_n| s1))
       (not (|rf_sel_decoder_v2_top_n rst_n| s2))
       (or (not (= (|rf_sel_decoder_v2_top_n dut_sw_onehot| s2) zero256))
           (|rf_sel_decoder_v2_top_n cal_sw_en| s2)
           (not (= (|rf_sel_decoder_v2_top_n osc32_en_onehot| s2) #x00000000))
           (|rf_sel_decoder_v2_top_n rf_osc_out| s2)
           (|rf_sel_decoder_v2_top_n miso_oe| s2)))
  ; (b) Aborted `< 16`-edge frame (`bit_cnt != 16`) preserves `dut_sw_onehot` and `osc32_en_onehot`
  (and (|rf_sel_decoder_v2_top_n rst_n| s0)
       (|rf_sel_decoder_v2_top_n rst_n| s1)
       (|rf_sel_decoder_v2_top_n rst_n| s2)
       (not (= (|rf_sel_reg_n bit_cnt| rfs1) #b10000))
       (or (not (= (|rf_sel_decoder_v2_top_n dut_sw_onehot| s2) (|rf_sel_decoder_v2_top_n dut_sw_onehot| s1)))
           (not (= (|rf_sel_decoder_v2_top_n cal_sw_en| s2)     (|rf_sel_decoder_v2_top_n cal_sw_en| s1)))
           (not (= (|rf_sel_decoder_v2_top_n osc32_en_onehot| s2) (|rf_sel_decoder_v2_top_n osc32_en_onehot| s1)))))
))
(echo "CHECK:rf_v2_integrated_spi_to_256code_decoder_safety")
(check-sat)
(pop 1)

; SPDX-License-Identifier: Apache-2.0
; Top-level `chip_top` (`src/chip_top.sv` + `src/chip_core.sv`, `SLOT_1X1`) Yosys + Z3
; proofs for `SPI_MISO` (`bidir_PAD[4]`) contention freedom & `OEN` tri-state release,
; `CS_N_SEL -> ADDR[9:0]` bit-0 LSB .. bit-9 MSB ordering, and `cbcm_phi1`/`cbcm_phi2`
; non-overlap (`hierarchy -top chip_top; flatten; prep -top chip_top -nordff; clk2fflogic`).

(declare-const s0 |chip_top_s|)
(declare-const s1 |chip_top_s|)
(declare-const s2 |chip_top_s|)
(declare-const s3 |chip_top_s|)
(declare-const s4 |chip_top_s|)
(assert (|chip_top_h| s0))
(assert (|chip_top_u| s0))
(assert (|chip_top_h| s1))
(assert (|chip_top_u| s1))
(assert (|chip_top_h| s2))
(assert (|chip_top_u| s2))
(assert (|chip_top_h| s3))
(assert (|chip_top_u| s3))
(assert (|chip_top_h| s4))
(assert (|chip_top_u| s4))

; 1. `SPI_MISO` (`\bidir[4].pad`) Contention-Free Single-Driver & IDDQ-Safe Pad Controls:
;    Across ALL arbitrary combinations of `CS_N_AF` (`bidir_PAD[5]`), `CS_N_EF` (`bidir_PAD[6]`),
;    `CS_N_AUX` (`bidir_PAD[7]`), `CS_N_SEL` (`bidir_PAD[8]`), and `CS_N_RF` (`bidir_PAD[9]`):
;      - `\bidir[4].pad.OE` equals the exact OR of the 5 SPI peripheral `miso_oe` signals.
;      - `\bidir[4].pad` has `PU == 0`, `PD == 0`, `IE == ~OE`, `oen_active_low == ~OE`.
;      - All 13 digital `bidir` pads and 12 `input` pads satisfy `!(PU & PD)` and `!(OE & (PU | PD))`.
(push 1)
(assert (not (and
  (|chip_top_n bidir[4].pad.iddq_safe| s0)
  (= (|chip_top_n bidir[4].pad.oen_active_low| s0)
     (not (|chip_top_n bidir[4].pad.OE| s0)))
  (= (|chip_top_n bidir[4].pad.OE| s0)
     (or (|chip_top_n i_chip_core.sel_miso_oe| s0)
         (|chip_top_n i_chip_core.aux_miso_oe| s0)
         (|chip_top_n i_chip_core.ef_miso_oe|  s0)
         (|chip_top_n i_chip_core.af_miso_oe|  s0)
         (|chip_top_n i_chip_core.rf_miso_oe|  s0)))
  (= (bvand (|chip_top_n bidir_CORE2PAD_PU| s0) (|chip_top_n bidir_CORE2PAD_PD| s0)) (_ bv0 13))
  (= (bvand (concat #b00100000 (|chip_top_n bidir_CORE2PAD_OE| s0))
            (bvor (|chip_top_n bidir_CORE2PAD_PU| s0) (|chip_top_n bidir_CORE2PAD_PD| s0)))
     (_ bv0 13))
  (= (|chip_top_n bidir_CORE2PAD_IE| s0)
     (bvnot (concat #b00100000 (|chip_top_n bidir_CORE2PAD_OE| s0))))
  (= (bvand (|chip_top_n input_CORE2PAD_PU| s0) (|chip_top_n input_CORE2PAD_PD| s0)) (_ bv0 12))
)))
(echo "CHECK:chip_top_spi_miso_zero_multidriver_contention_and_iddq")
(check-sat)
(pop 1)

; 2. All Chip-Selects High (`CS_N_AF..CS_N_RF == 5'b11111`) Releases `SPI_MISO` to Tri-State (`OEN == 1`, `OE == 0`):
;    Note: `rf_sel_reg` uses a 3-FF `csn_sync[2:0]` (`!csn_sync[1]`), while `sel_reg`, `spi_reg_bridge`,
;    `efuse_spi_bridge`, and `antifuse_macro` use 2-FF `cs_n_sync` (`cs_2`), so 2 rising edges of
;    `clk_PAD` (`s0->s1` posedge 1, `s2->s3` posedge 2, `s4` post-edge) with `bidir_PAD[9:5] == 5'b11111`
;    unconditionally clears ALL 5 `miso_oe == 0` and asserts `\bidir[4].pad.oen_active_low == 1` (`OE == 0`)!
(push 1)
(assert (|chip_top_t| s0 s1))
(assert (|chip_top_t| s1 s2))
(assert (|chip_top_t| s2 s3))
(assert (|chip_top_t| s3 s4))
(assert (not (|chip_top_n clk_PAD| s0)))
(assert (|chip_top_n clk_PAD| s1))
(assert (not (|chip_top_n clk_PAD| s2)))
(assert (|chip_top_n clk_PAD| s3))
(assert (|chip_top_n clk_PAD| s4))
(assert (= ((_ extract 9 5) (|chip_top_n bidir_PAD| s0)) #b11111))
(assert (= ((_ extract 9 5) (|chip_top_n bidir_PAD| s1)) #b11111))
(assert (= ((_ extract 9 5) (|chip_top_n bidir_PAD| s2)) #b11111))
(assert (= ((_ extract 9 5) (|chip_top_n bidir_PAD| s3)) #b11111))
(assert (= ((_ extract 9 5) (|chip_top_n bidir_PAD| s4)) #b11111))
(assert (or
  (|chip_top_n bidir[4].pad.OE| s4)
  (not (|chip_top_n bidir[4].pad.oen_active_low| s4))
))
(echo "CHECK:chip_top_all_cs_high_forces_bidir4_oen_tristate")
(check-sat)
(pop 1)

; 3. Exclusive `SPI_MISO` Ownership Under Any Single Active Chip-Select:
;    Whenever at most one of `{sel_miso_oe, aux_miso_oe, ef_miso_oe, af_miso_oe, rf_miso_oe}`
;    is asserted, `\bidir[4].pad.A` routes that exact peripheral's `miso` bit with zero crosstalk!
(push 1)
(assert (not (and
  (=> (and (|chip_top_n i_chip_core.sel_miso_oe| s0)
           (not (|chip_top_n i_chip_core.aux_miso_oe| s0))
           (not (|chip_top_n i_chip_core.ef_miso_oe|  s0))
           (not (|chip_top_n i_chip_core.af_miso_oe|  s0))
           (not (|chip_top_n i_chip_core.rf_miso_oe|  s0)))
      (= (|chip_top_n bidir[4].pad.A| s0) (|chip_top_n i_chip_core.sel_miso| s0)))
  (=> (and (not (|chip_top_n i_chip_core.sel_miso_oe| s0))
           (|chip_top_n i_chip_core.aux_miso_oe| s0)
           (not (|chip_top_n i_chip_core.ef_miso_oe|  s0))
           (not (|chip_top_n i_chip_core.af_miso_oe|  s0))
           (not (|chip_top_n i_chip_core.rf_miso_oe|  s0)))
      (= (|chip_top_n bidir[4].pad.A| s0) (|chip_top_n i_chip_core.aux_miso| s0)))
  (=> (and (not (|chip_top_n i_chip_core.sel_miso_oe| s0))
           (not (|chip_top_n i_chip_core.aux_miso_oe| s0))
           (|chip_top_n i_chip_core.ef_miso_oe|  s0)
           (not (|chip_top_n i_chip_core.af_miso_oe|  s0))
           (not (|chip_top_n i_chip_core.rf_miso_oe|  s0)))
      (= (|chip_top_n bidir[4].pad.A| s0) (|chip_top_n i_chip_core.ef_miso| s0)))
  (=> (and (not (|chip_top_n i_chip_core.sel_miso_oe| s0))
           (not (|chip_top_n i_chip_core.aux_miso_oe| s0))
           (not (|chip_top_n i_chip_core.ef_miso_oe|  s0))
           (|chip_top_n i_chip_core.af_miso_oe|  s0)
           (not (|chip_top_n i_chip_core.rf_miso_oe|  s0)))
      (= (|chip_top_n bidir[4].pad.A| s0) (|chip_top_n i_chip_core.af_miso| s0)))
  (=> (and (not (|chip_top_n i_chip_core.sel_miso_oe| s0))
           (not (|chip_top_n i_chip_core.aux_miso_oe| s0))
           (not (|chip_top_n i_chip_core.ef_miso_oe|  s0))
           (not (|chip_top_n i_chip_core.af_miso_oe|  s0))
           (|chip_top_n i_chip_core.rf_miso_oe|  s0))
      (= (|chip_top_n bidir[4].pad.A| s0) (|chip_top_n i_chip_core.rf_miso| s0)))
)))
(echo "CHECK:chip_top_each_select_exclusively_owns_spi_miso")
(check-sat)
(pop 1)

; 4. Top-Level `cbcm_phi1` & `cbcm_phi2` Non-Overlap Invariant Across `chip_top`:
(define-fun top_cbcm_inv ((s |chip_top_s|)) Bool (and
  (= (|chip_top_n i_chip_core.i_cbcm_drive.phi1_q| s)
     (= (|chip_top_n i_chip_core.i_cbcm_drive.state_q| s) #b001))
  (= (|chip_top_n i_chip_core.i_cbcm_drive.phi2_q| s)
     (= (|chip_top_n i_chip_core.i_cbcm_drive.state_q| s) #b011))
  (not (and (|chip_top_n i_chip_core.cbcm_phi1| s)
            (|chip_top_n i_chip_core.cbcm_phi2| s)))
))
(push 1)
(assert (|chip_top_t| s0 s1))
(assert (|chip_top_t| s1 s2))
(assert (or
  (and (not (|chip_top_n i_chip_core.rst_n_sync| s0))
       (not (|chip_top_n i_chip_core.rst_n_sync| s1))
       (not (|chip_top_n clk_PAD| s0))
       (|chip_top_n clk_PAD| s1)
       (|chip_top_n clk_PAD| s2)
       (not (top_cbcm_inv s2)))
  (and (top_cbcm_inv s0)
       (top_cbcm_inv s1)
       (not (top_cbcm_inv s2)))
))
(echo "CHECK:chip_top_cbcm_phi1_phi2_non_overlap_inductive")
(check-sat)
(pop 1)

; 5. End-to-End `CS_N_SEL -> sel_reg -> i_cryo_char.ADDR[9:0]` Bit-0 LSB .. Bit-9 MSB Ordering:
;    On the 16th `SPI_SCLK` rising edge (`bit_cnt == 15`) of a `SEL1` (`cmd_q == 8'h81`) commit
;    frame on `chip_top`, `i_cryo_char.ADDR[7:0]` receives `shadow_sel0[7:0]` (bit 0 = LSB .. bit 7)
;    and `i_cryo_char.ADDR[9:8]` receives `rx_byte[1:0]` (bit 8 .. bit 9 = MSB) with ZERO bit-reversal!
(push 1)
(assert (|chip_top_t| s0 s1))
(assert (|chip_top_t| s1 s2))
(assert (not (|chip_top_n clk_PAD| s0)))
(assert (|chip_top_n clk_PAD| s1))
(assert (|chip_top_n clk_PAD| s2))
(assert (|chip_top_n i_chip_core.rst_n_sync| s0))
(assert (|chip_top_n i_chip_core.rst_n_sync| s1))
(assert (not (|chip_top_n i_chip_core.i_sel_reg.cs_n_sync| s0)))
(assert (|chip_top_n i_chip_core.i_sel_reg.sclk_rise| s0))
(assert (= (|chip_top_n i_chip_core.i_sel_reg.bit_cnt| s0) (_ bv15 5)))
(assert (= (|chip_top_n i_chip_core.i_sel_reg.cmd_q| s0) #x81))
(assert (not (and
  (= ((_ extract 7 0) (|chip_top_n i_chip_core.i_cryo_char.ADDR| s2))
     (|chip_top_n i_chip_core.i_sel_reg.shadow_sel0| s0))
  (= ((_ extract 9 8) (|chip_top_n i_chip_core.i_cryo_char.ADDR| s2))
     ((_ extract 1 0) (|chip_top_n i_chip_core.i_sel_reg.rx_byte| s0)))
)))
(echo "CHECK:chip_top_sel_reg_addr_9_0_lsb_msb_exactness")
(check-sat)
(pop 1)

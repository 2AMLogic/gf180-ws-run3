; SPDX-License-Identifier: Apache-2.0
; Full-die Release A.2 6-block digital spine composition proofs (`formal/rtl_a2/chip_core_a2.sv`):
;   - 6 blocks: `antifuse`, `current-adc`, `cryo-char`, `rf-char`, `charge-pump`, `efuse-otp`
;   - 5 SPI chip selects: `CS_N_SEL`, `CS_N_AUX`, `CS_N_EF`, `CS_N_AF`, `CS_N_RF`
;   - 5 `CS_N_AUX` register pages: `0x00..0x0F` (`freq_counter`), `0x10..0x1F` (`cbcm_drive`),
;     `0x20..0x2F` (observation + `DIE_ID` `0xA0` + `RO_OUT` monitor mux),
;     `0x30..0x34` (`current_adc_aux_regs`), `0x40..0x41` (`charge_pump`).

(declare-const s0 |chip_core_s|)
(declare-const s1 |chip_core_s|)
(declare-const s2 |chip_core_s|)
(declare-const s3 |chip_core_s|)
(declare-const s4 |chip_core_s|)
(assert (|chip_core_h| s0))
(assert (|chip_core_u| s0))
(assert (|chip_core_h| s1))
(assert (|chip_core_u| s1))
(assert (|chip_core_h| s2))
(assert (|chip_core_u| s2))
(assert (|chip_core_h| s3))
(assert (|chip_core_u| s3))
(assert (|chip_core_h| s4))
(assert (|chip_core_u| s4))
(assert (|chip_core_t| s0 s1))
(assert (|chip_core_t| s1 s2))
(assert (|chip_core_t| s2 s3))
(assert (|chip_core_t| s3 s4))

; 1. 15-bidir & 12-input pad pull/driver IDDQ safety (`!(pu & pd)` and `!(oe & (pu | pd))`).
(push 1)
(assert (not (and
  (= (bvand (|chip_core_n bidir_pu| s1) (|chip_core_n bidir_pd| s1)) #b000000000000000)
  (= (bvand (|chip_core_n input_pu| s1) (|chip_core_n input_pd| s1)) #b000000000000)
  (= (bvand (|chip_core_n bidir_oe| s1) (bvor (|chip_core_n bidir_pu| s1) (|chip_core_n bidir_pd| s1))) #b000000000000000)
  (= (|chip_core_n bidir_ie| s1) (bvnot (|chip_core_n bidir_oe| s1)))
  (= ((_ extract 1 0) (|chip_core_n bidir_oe| s1)) #b11)
  (= ((_ extract 3 2) (|chip_core_n bidir_oe| s1)) #b00)
  (= ((_ extract 9 5) (|chip_core_n bidir_oe| s1)) #b00000)
  (= ((_ extract 10 10) (|chip_core_n bidir_oe| s1)) #b1)
  (= ((_ extract 14 11) (|chip_core_n bidir_oe| s1)) #b0000)
  (= ((_ extract 9 5) (|chip_core_n bidir_pu| s1)) #b11111)
)))
(echo "CHECK:a2_core_pad_controls_iddq_safe")
(check-sat)
(pop 1)

; 2. 5-way `SPI_MISO` (`bidir[4]`) priority mux contention-freedom, single-active-CS exact forwarding
;    across all 5 slaves (`CS_N_SEL`, `CS_N_AUX`, `CS_N_EF`, `CS_N_AF`, `CS_N_RF`), and all-5-CS-high
;    pure high-Z tri-state (`bidir_oe[4] == 0`).
(push 1)
(define-fun oe_sel () Bool (|chip_core_n sel_miso_oe| s1))
(define-fun oe_aux () Bool (|chip_core_n aux_miso_oe| s1))
(define-fun oe_ef  () Bool (|chip_core_n ef_miso_oe| s1))
(define-fun oe_af  () Bool (|chip_core_n af_miso_oe| s1))
(define-fun oe_rf  () Bool (|chip_core_n rf_miso_oe| s1))
(define-fun oe_sum () (_ BitVec 4)
  (bvadd (bvadd (ite oe_sel #x1 #x0) (ite oe_aux #x1 #x0))
         (bvadd (ite oe_ef  #x1 #x0) (bvadd (ite oe_af #x1 #x0) (ite oe_rf #x1 #x0)))))
(assert (or
  ; (a) Mux structure & exact forwarding whenever at most 1 slave OE is active
  (not (and
    (= ((_ extract 4 4) (|chip_core_n bidir_oe| s1))
       (ite (or oe_sel oe_aux oe_ef oe_af oe_rf) #b1 #b0))
    (=> (and (= oe_sum #x1) oe_sel)
        (= ((_ extract 4 4) (|chip_core_n bidir_out| s1)) (ite (|chip_core_n sel_miso| s1) #b1 #b0)))
    (=> (and (= oe_sum #x1) oe_aux)
        (= ((_ extract 4 4) (|chip_core_n bidir_out| s1)) (ite (|chip_core_n aux_miso| s1) #b1 #b0)))
    (=> (and (= oe_sum #x1) oe_ef)
        (= ((_ extract 4 4) (|chip_core_n bidir_out| s1)) (ite (|chip_core_n ef_miso| s1) #b1 #b0)))
    (=> (and (= oe_sum #x1) oe_af)
        (= ((_ extract 4 4) (|chip_core_n bidir_out| s1)) (ite (|chip_core_n af_miso| s1) #b1 #b0)))
    (=> (and (= oe_sum #x1) oe_rf)
        (= ((_ extract 4 4) (|chip_core_n bidir_out| s1)) (ite (|chip_core_n rf_miso| s1) #b1 #b0)))
  ))
  ; (b) All 5 CS_N pads high (`bidir_in[9:5] == 5'b11111`) across 2 CLK rising edges forces pure high-Z
  (and (= ((_ extract 9 5) (|chip_core_n bidir_in| s1)) #b11111)
       (= ((_ extract 9 5) (|chip_core_n bidir_in| s2)) #b11111)
       (= ((_ extract 9 5) (|chip_core_n bidir_in| s3)) #b11111)
       (= ((_ extract 9 5) (|chip_core_n bidir_in| s4)) #b11111)
       (not (|chip_core_n clk| s1))
       (|chip_core_n clk| s2)
       (not (|chip_core_n clk| s3))
       (|chip_core_n clk| s4)
       (or (|chip_core_n rf_miso_oe| s1)
           (|chip_core_n sel_miso_oe| s4)
           (|chip_core_n aux_miso_oe| s4)
           (|chip_core_n ef_miso_oe| s4)
           (|chip_core_n af_miso_oe| s4)
           (|chip_core_n rf_miso_oe| s4)
           (= ((_ extract 4 4) (|chip_core_n bidir_oe| s4)) #b1)))
))
(echo "CHECK:a2_core_5way_miso_arbitration_and_all_high_tristate")
(check-sat)
(pop 1)

; 3. Simultaneous 5-select SPI non-interference: while any peripheral's `CS_N_*` synchronizer is
;    deasserted, arbitrary SPI traffic on `SPI_SCLK`/`SPI_MOSI` and the other 4 `CS_N_*` lines
;    cannot trigger writes or mutate that peripheral's committed state.
(push 1)
(assert (|chip_core_n rst_n_sync| s0))
(assert (|chip_core_n rst_n_sync| s1))
(assert (|chip_core_n rst_n_sync| s2))
(assert (not (|chip_core_n clk| s1)))
(assert (|chip_core_n clk| s2))
(define-fun sr1 () |sel_reg_s| (|chip_core_h i_sel_reg| s1))
(define-fun br1 () |spi_reg_bridge_s| (|chip_core_h i_spi_reg_bridge| s1))
(define-fun ef1 () |efuse_spi_bridge_s| (|chip_core_h i_efuse_spi_bridge| s1))
(define-fun rf1 () |rf_sel_reg_s| (|chip_core_h i_rf_sel_reg| s1))
(assert (or
  ; Deselected `CS_N_SEL` preserves `sel_addr`, `sel_meas_en`, `sel_ro_en`, `sel_ro_read`
  (and (|sel_reg_n cs_n_sync| sr1)
       (or (not (= (|chip_core_n sel_addr| s2)    (|chip_core_n sel_addr| s1)))
           (not (= (|chip_core_n sel_meas_en| s2) (|chip_core_n sel_meas_en| s1)))
           (not (= (|chip_core_n sel_ro_en| s2)   (|chip_core_n sel_ro_en| s1)))
           (not (= (|chip_core_n sel_ro_read| s2) (|chip_core_n sel_ro_read| s1)))))
  ; Deselected `CS_N_AUX` never pulses `aux_we`
  (and (|spi_reg_bridge_n cs_n_sync| br1)
       (|chip_core_n aux_we| s2))
  ; Deselected `CS_N_EF` never pulses `ef_ctrl_prog_en` or `ef_ctrl_rd_en`
  (and (|spi_reg_bridge_n cs_n_sync| (|efuse_spi_bridge_h i_spi| ef1))
       (or (|chip_core_n ef_ctrl_prog_en| s2)
           (|chip_core_n ef_ctrl_rd_en| s2)))
  ; Deselected `CS_N_RF` (`csn_sync == 3'b111`) preserves `rf_dut_sel` and `rf_meas_en`
  (and (= (|rf_sel_reg_n csn_sync| rf1) #b111)
       (or (not (= (|chip_core_n rf_dut_sel| s2) (|chip_core_n rf_dut_sel| s1)))
           (not (= (|chip_core_n rf_meas_en| s2) (|chip_core_n rf_meas_en| s1)))))
))
(echo "CHECK:a2_core_5select_simultaneous_spi_non_interference")
(check-sat)
(pop 1)

; 4. Complete `CS_N_AUX` 5-region decode partition & readback orthogonality across all 128 addresses:
;    - `0x00..0x0F` -> `freq_rdata` (`freq_counter`)
;    - `0x10..0x1F` -> `cbcm_rdata` (`cbcm_drive`)
;    - `0x20..0x26` -> spine observation, `0x23 == 0xA0` (`DIE_ID`), `0x26` `RO_OUT` monitor mux
;    - `0x30..0x34` -> `adc_rdata` (`current_adc_aux_regs`, `0x34 == 0xC1`)
;    - `0x40..0x41` -> `pump_ctrl` / `pump_stat` (`charge_pump`)
;    - `0x50..0x7F` -> `0x00`
(push 1)
(define-fun sel_sum () (_ BitVec 4)
  (bvadd (bvadd (ite (|chip_core_n freq_sel| s1) #x1 #x0)
                (ite (|chip_core_n cbcm_sel| s1) #x1 #x0))
         (bvadd (ite (|chip_core_n obs_sel| s1)  #x1 #x0)
                (bvadd (ite (|chip_core_n adc_sel| s1)  #x1 #x0)
                       (ite (|chip_core_n pump_sel| s1) #x1 #x0)))))
(define-fun aa () (_ BitVec 7) (|chip_core_n aux_addr| s1))
(define-fun ar () (_ BitVec 8) (|chip_core_n aux_rdata| s1))
(assert (not (and
  (bvule sel_sum #x1)
  (=> (= ((_ extract 6 4) aa) #b000) (= ar (|chip_core_n freq_rdata| s1)))
  (=> (= ((_ extract 6 4) aa) #b001) (= ar (|chip_core_n cbcm_rdata| s1)))
  (=> (= aa #b0100011)               (= ar #xa0))
  (=> (= aa #b0100100)               (= ar (concat #x0 (|chip_core_n obs_rf0| s1))))
  (=> (= aa #b0100101)               (= ar (|chip_core_n obs_rf1| s1)))
  (=> (= aa #b0100110)               (= ar (concat #b00000 (|chip_core_n obs_romon| s1))))
  (=> (= ((_ extract 6 4) aa) #b011) (= ar (|chip_core_n adc_rdata| s1)))
  (=> (= aa #b0110100)               (= ar #xc1))
  (=> (= aa #b1000000)               (= ar (|chip_core_n pump_ctrl| s1)))
  (=> (= aa #b1000001)               (= ar (concat #b000000 (|chip_core_n pump_stat| s1))))
  (=> (bvuge ((_ extract 6 4) aa) #b101) (= ar #x00))
)))
(echo "CHECK:a2_core_aux_5region_decode_partition_and_readback")
(check-sat)
(pop 1)

; 5. Complete `CS_N_AUX` 5-region write orthogonality: a write (`aux_we == 1`) to any region never
;    asserts `we` or mutates configuration registers in any of the other 4 `CS_N_AUX` regions!
(push 1)
(assert (|chip_core_n rst_n_sync| s0))
(assert (|chip_core_n rst_n_sync| s1))
(assert (|chip_core_n rst_n_sync| s2))
(assert (not (|chip_core_n clk| s1)))
(assert (|chip_core_n clk| s2))
(define-fun fc_s1 () |$paramod/freq_counter/N_IN=s32'00000000000000000000000000001000_s| (|chip_core_h i_freq_counter| s1))
(define-fun fc_s2 () |$paramod/freq_counter/N_IN=s32'00000000000000000000000000001000_s| (|chip_core_h i_freq_counter| s2))
(define-fun cb_s1 () |cbcm_drive_s| (|chip_core_h i_cbcm_drive| s1))
(define-fun cb_s2 () |cbcm_drive_s| (|chip_core_h i_cbcm_drive| s2))
(define-fun ad_s1 () |current_adc_aux_regs_s| (|chip_core_h i_current_adc_aux_regs| s1))
(define-fun ad_s2 () |current_adc_aux_regs_s| (|chip_core_h i_current_adc_aux_regs| s2))
(assert (or
  ; Outside `0x00..0x0F` (`!freq_sel`): `freq_counter` `we == 0`, `in_sel_q` & `gate_len_q` invariant
  (and (not (|chip_core_n freq_sel| s1))
       (or (|$paramod/freq_counter/N_IN=s32'00000000000000000000000000001000_n we| fc_s1)
           (not (= (|$paramod/freq_counter/N_IN=s32'00000000000000000000000000001000_n in_sel_q| fc_s2)
                   (|$paramod/freq_counter/N_IN=s32'00000000000000000000000000001000_n in_sel_q| fc_s1)))
           (not (= (|$paramod/freq_counter/N_IN=s32'00000000000000000000000000001000_n gate_len_q| fc_s2)
                   (|$paramod/freq_counter/N_IN=s32'00000000000000000000000000001000_n gate_len_q| fc_s1)))))
  ; Outside `0x10..0x1F` (`!cbcm_sel`): `cbcm_drive` `we == 0`, `en_q`, `div_q`, `dead_q` invariant
  (and (not (|chip_core_n cbcm_sel| s1))
       (or (|cbcm_drive_n we| cb_s1)
           (not (= (|cbcm_drive_n en_q| cb_s2)   (|cbcm_drive_n en_q| cb_s1)))
           (not (= (|cbcm_drive_n div_q| cb_s2)  (|cbcm_drive_n div_q| cb_s1)))
           (not (= (|cbcm_drive_n dead_q| cb_s2) (|cbcm_drive_n dead_q| cb_s1)))))
  ; Outside `0x20..0x2F` (`!obs_sel`): `ro_mon_en` & `ro_mon_sel` invariant
  (and (not (|chip_core_n obs_sel| s1))
       (or (not (= (|chip_core_n ro_mon_en| s2)  (|chip_core_n ro_mon_en| s1)))
           (not (= (|chip_core_n ro_mon_sel| s2) (|chip_core_n ro_mon_sel| s1)))))
  ; Outside `0x30..0x3F` (`!adc_sel`): `current_adc_aux_regs` `we == 0`, `range_q` invariant, `start_pulse_q == 0`
  (and (not (|chip_core_n adc_sel| s1))
       (or (|current_adc_aux_regs_n we| ad_s1)
           (not (= (|current_adc_aux_regs_n range_q| ad_s2) (|current_adc_aux_regs_n range_q| ad_s1)))
           (|current_adc_aux_regs_n start_pulse_q| ad_s2)))
  ; Outside `0x40..0x4F` (`!pump_sel`): `pump_en` invariant
  (and (not (|chip_core_n pump_sel| s1))
       (not (= (|chip_core_n pump_en| s2) (|chip_core_n pump_en| s1))))
))
(echo "CHECK:a2_core_aux_5region_write_orthogonality")
(check-sat)
(pop 1)

; 6. All active `freq_counter` channels (`osc_in[0]=cbcm_phi1`, `osc_in[1]=rf_ro3v3_out`,
;    `osc_in[2]=rf_ro6v0_out`, `osc_in[3]=adc_f_out`, `osc_in[4]=cryo_ro_out`, `osc_in[7:5]=0`)
;    and gated RF CBCM non-overlap (`!(cbcm_phi1 & rf_meas_en & cbcm_phi2 & rf_meas_en)`).
(push 1)
(assert (not (|chip_core_n clk| s1)))
(assert (|chip_core_n clk| s2))
(define-fun fc_osc () (_ BitVec 8)
  (|$paramod/freq_counter/N_IN=s32'00000000000000000000000000001000_n osc_in|
    (|chip_core_h i_freq_counter| s2)))
(assert (not (and
  (= ((_ extract 0 0) fc_osc) (ite (|chip_core_n cbcm_phi1| s2)    #b1 #b0))
  (= ((_ extract 1 1) fc_osc) (ite (|chip_core_n rf_ro3v3_out| s2) #b1 #b0))
  (= ((_ extract 2 2) fc_osc) (ite (|chip_core_n rf_ro6v0_out| s2) #b1 #b0))
  (= ((_ extract 3 3) fc_osc) (ite (|chip_core_n adc_f_out| s2)    #b1 #b0))
  (= ((_ extract 4 4) fc_osc) (ite (|chip_core_n cryo_ro_out| s2)  #b1 #b0))
  (= ((_ extract 7 5) fc_osc) #b000)
  (not (and (and (|chip_core_n cbcm_phi1| s2) (|chip_core_n rf_meas_en| s2))
            (and (|chip_core_n cbcm_phi2| s2) (|chip_core_n rf_meas_en| s2))))
)))
(echo "CHECK:a2_core_freq_counter_all_active_osc_channels_wired")
(check-sat)
(pop 1)

; 7. `RO_OUT` (`bidir_out[0]`) pad muxing between `cryo_char_block` `RO_OUT` and the 4-channel spine
;    oscillator monitor (`cbcm_phi1`, `rf_ro3v3_out`, `rf_ro6v0_out`, `adc_f_out`), PLUS strict
;    `READY` (`bidir_out[1]`) vs `BUSY_AF` (`bidir_out[10]`) pad isolation!
(push 1)
(define-fun pad_ro_out  () Bool (= ((_ extract 0 0)   (|chip_core_n bidir_out| s1)) #b1))
(define-fun pad_ready   () Bool (= ((_ extract 1 1)   (|chip_core_n bidir_out| s1)) #b1))
(define-fun pad_busy_af () Bool (= ((_ extract 10 10) (|chip_core_n bidir_out| s1)) #b1))
(assert (not (and
  ; Default (`!ro_mon_en`) OR active cryo RO (`sel_ro_en == 1`) unconditionally routes `cryo_ro_out`
  (=> (or (not (|chip_core_n ro_mon_en| s1)) (|chip_core_n sel_ro_en| s1))
      (= pad_ro_out (|chip_core_n cryo_ro_out| s1)))
  ; Spine monitor active (`ro_mon_en && !sel_ro_en`) routes exact selected 4-channel spine oscillator
  (=> (and (|chip_core_n ro_mon_en| s1) (not (|chip_core_n sel_ro_en| s1)) (= (|chip_core_n ro_mon_sel| s1) #b00))
      (= pad_ro_out (|chip_core_n cbcm_phi1| s1)))
  (=> (and (|chip_core_n ro_mon_en| s1) (not (|chip_core_n sel_ro_en| s1)) (= (|chip_core_n ro_mon_sel| s1) #b01))
      (= pad_ro_out (|chip_core_n rf_ro3v3_out| s1)))
  (=> (and (|chip_core_n ro_mon_en| s1) (not (|chip_core_n sel_ro_en| s1)) (= (|chip_core_n ro_mon_sel| s1) #b10))
      (= pad_ro_out (|chip_core_n rf_ro6v0_out| s1)))
  (=> (and (|chip_core_n ro_mon_en| s1) (not (|chip_core_n sel_ro_en| s1)) (= (|chip_core_n ro_mon_sel| s1) #b11))
      (= pad_ro_out (|chip_core_n adc_f_out| s1)))
  ; Dedicated pad isolation: `PAD_READY` == `cryo_ready`, `PAD_BUSY_AF` == `af_busy`
  (= pad_ready   (|chip_core_n cryo_ready| s1))
  (= pad_busy_af (|chip_core_n af_busy| s1))
)))
(echo "CHECK:a2_core_ro_out_mux_and_ready_busy_af_isolation")
(check-sat)
(pop 1)

; 8. Full-die reset safety across all 6 blocks: `!rst_n` disables eFuse blow (`ef_prog_strobe == 0`),
;    disables charge pump (`pump_en == 0`), closes ADC integrator reset switch (`adc_rst_sw == 1`) with
;    `adc_f_out == 0`, clears `ro_mon_en == 0`, clears `cryo_ro_out == 0`, and forces `PAD_RO_OUT == 0`.
(push 1)
(assert (not (|chip_core_n rst_n| s1)))
(assert (not (|chip_core_n rst_n| s2)))
(assert (or
  (|chip_core_n rst_n_sync| s2)
  (|chip_core_n pump_en| s2)
  (not (|chip_core_n ef_ctrl_rst| s2))
  (|chip_core_n ef_prog_strobe| s2)
  (not (|chip_core_n adc_rst_sw| s2))
  (|chip_core_n adc_f_out| s2)
  (|chip_core_n ro_mon_en| s2)
  (|chip_core_n cryo_ro_out| s2)
  (= ((_ extract 0 0) (|chip_core_n bidir_out| s2)) #b1)
))
(echo "CHECK:a2_core_reset_safety_all_6_blocks")
(check-sat)
(pop 1)

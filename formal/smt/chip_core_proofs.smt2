; SPDX-License-Identifier: Apache-2.0
; Full-spine integration proofs for src/chip_core.sv (integrating sel_reg, spi_reg_bridge, cbcm_drive, freq_counter).
; Appended after Yosys `read_verilog -sv src/*.sv; prep -top chip_core -nordff; clk2fflogic; write_smt2 -wires`.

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

; 1. Pad ring pull/driver IDDQ safety across all 25 bidir pads and 12 input pads.
(push 1)
(assert (not (and
  (= (bvand (|chip_core_n bidir_pu| s1) (|chip_core_n bidir_pd| s1)) #b0000000000000000000000000)
  (= (bvand (|chip_core_n input_pu| s1) (|chip_core_n input_pd| s1)) #b000000000000)
  (= (bvand (|chip_core_n bidir_oe| s1) (bvor (|chip_core_n bidir_pu| s1) (|chip_core_n bidir_pd| s1))) #b0000000000000000000000000)
  (= (|chip_core_n bidir_ie| s1) (bvnot (|chip_core_n bidir_oe| s1)))
  (= ((_ extract 1 0) (|chip_core_n bidir_oe| s1)) #b11)
  (= ((_ extract 3 2) (|chip_core_n bidir_oe| s1)) #b00)
  (= ((_ extract 24 5) (|chip_core_n bidir_oe| s1)) #b00000000000000000000)
  (= ((_ extract 8 5) (|chip_core_n bidir_pu| s1)) #b1111)
)))
(echo "CHECK:core_pad_controls_iddq_safe")
(check-sat)
(pop 1)

; 2. Shared SPI_MISO mutual exclusion (disjoint synchronized CS_N_*) and unconditional bus release
;    to high-Z (bidir_oe[4] == 0) whenever CS_N_SEL == 1 && CS_N_AUX == 1 across 2 CLK edges.
(push 1)
(define-fun sel_cs_sync_s1 () Bool (|sel_reg_n cs_n_sync| (|chip_core_h i_sel_reg| s1)))
(define-fun aux_cs_sync_s1 () Bool (|spi_reg_bridge_n cs_n_sync| (|chip_core_h i_spi_reg_bridge| s1)))
(assert (or
  ; (a) Disjoint synchronized CS_N implies mutual exclusion of sel_miso_oe and aux_miso_oe
  (and (or sel_cs_sync_s1 aux_cs_sync_s1)
       (|chip_core_n sel_miso_oe| s1)
       (|chip_core_n aux_miso_oe| s1))
  ; (b) CS_N_SEL == 1 and CS_N_AUX == 1 across two CLK rising edges forces bidir_oe[4] == 0
  (and (|chip_core_n cs_n_sel| s1) (|chip_core_n cs_n_aux| s1)
       (|chip_core_n cs_n_sel| s2) (|chip_core_n cs_n_aux| s2)
       (|chip_core_n cs_n_sel| s3) (|chip_core_n cs_n_aux| s3)
       (not (|chip_core_n clk| s1))
       (|chip_core_n clk| s2)
       (not (|chip_core_n clk| s3))
       (|chip_core_n clk| s4)
       (or (|chip_core_n sel_miso_oe| s4)
           (|chip_core_n aux_miso_oe| s4)
           (= ((_ extract 4 4) (|chip_core_n bidir_oe| s4)) #b1)))
))
(echo "CHECK:core_miso_mutual_exclusion_and_bus_release")
(check-sat)
(pop 1)

; 3. Deterministic priority mux on SPI_MISO (bidir[4]) prevents internal multi-driver fight unconditionally.
(push 1)
(assert (not (and
  (= ((_ extract 4 4) (|chip_core_n bidir_oe| s1))
     (ite (or (|chip_core_n sel_miso_oe| s1) (|chip_core_n aux_miso_oe| s1)) #b1 #b0))
  (= ((_ extract 4 4) (|chip_core_n bidir_out| s1))
     (ite (|chip_core_n sel_miso_oe| s1)
          (ite (|chip_core_n sel_miso| s1) #b1 #b0)
          (ite (|chip_core_n aux_miso_oe| s1)
               (ite (|chip_core_n aux_miso| s1) #b1 #b0)
               #b0)))
)))
(echo "CHECK:core_miso_priority_mux_contention_free")
(check-sat)
(pop 1)

; 4. Top-level CBCM non-overlap across integrated chip_core CLK edges.
(push 1)
(assert (not (|chip_core_n clk| s1)))
(assert (|chip_core_n clk| s2))
(assert (and (|chip_core_n cbcm_phi1| s2) (|chip_core_n cbcm_phi2| s2)))
(echo "CHECK:core_cbcm_non_overlap_top")
(check-sat)
(pop 1)

; 5. Auxiliary readback decode & Release A.0 signature (0x20..0x23).
(push 1)
(assert (not (and
  (=> (= (|chip_core_n aux_addr| s1) #b0100011)
      (= (|chip_core_n aux_rdata| s1) #xa0))
  (=> (= (|chip_core_n aux_addr| s1) #b0100000)
      (= (|chip_core_n aux_rdata| s1) ((_ extract 7 0) (|chip_core_n sel_addr| s1))))
  (=> (= (|chip_core_n aux_addr| s1) #b0100001)
      (= (|chip_core_n aux_rdata| s1)
         (concat #b000
                 (ite (|chip_core_n sel_ro_read| s1) #b1 #b0)
                 (ite (|chip_core_n sel_ro_en| s1) #b1 #b0)
                 (ite (|chip_core_n sel_meas_en| s1) #b1 #b0)
                 ((_ extract 9 8) (|chip_core_n sel_addr| s1)))))
  (=> (= (|chip_core_n aux_addr| s1) #b0100010)
      (= (|chip_core_n aux_rdata| s1)
         (concat #b00000
                 (ite (|chip_core_n cbcm_phi2| s1) #b1 #b0)
                 (ite (|chip_core_n cbcm_phi1| s1) #b1 #b0)
                 (ite (|chip_core_n freq_done| s1) #b1 #b0))))
)))
(echo "CHECK:core_aux_observation_and_a0_signature")
(check-sat)
(pop 1)

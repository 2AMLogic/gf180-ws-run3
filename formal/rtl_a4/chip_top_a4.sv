// SPDX-FileCopyrightText: © 2025 Project Template Contributors
// SPDX-License-Identifier: Apache-2.0

`default_nettype none

`ifndef SLOT_1X1
`include "generated_defines.svh"
`endif
`include "slot_defines.svh"

`ifdef PAD_gf180mcu_ocd_io
`define gf180mcu_xxx_io__vdd gf180mcu_ocd_io__vdd
`define gf180mcu_xxx_io__vss gf180mcu_ocd_io__vss
`define gf180mcu_xxx_io__dvdd gf180mcu_ocd_io__dvdd
`define gf180mcu_xxx_io__dvss gf180mcu_ocd_io__dvss
`define gf180mcu_xxx_io__in_s gf180mcu_ocd_io__in_s
`define gf180mcu_xxx_io__in_c gf180mcu_ocd_io__in_c
`define gf180mcu_xxx_io__bi_24t gf180mcu_ocd_io__bi_24t
`define gf180mcu_xxx_io__asig_5p0 gf180mcu_ocd_io__asig_5p0
`else
`define gf180mcu_xxx_io__vdd gf180mcu_fd_io__dvdd
`define gf180mcu_xxx_io__vss gf180mcu_fd_io__dvss
`define gf180mcu_xxx_io__dvdd gf180mcu_fd_io__dvdd
`define gf180mcu_xxx_io__dvss gf180mcu_fd_io__dvss
`define gf180mcu_xxx_io__in_s gf180mcu_fd_io__in_s
`define gf180mcu_xxx_io__in_c gf180mcu_fd_io__in_c
`define gf180mcu_xxx_io__bi_24t gf180mcu_fd_io__bi_24t
`define gf180mcu_xxx_io__asig_5p0 gf180mcu_fd_io__asig_5p0
`endif

module chip_top #(
    // Power/ground pads for I/O
    parameter NUM_DVDD_PADS = `NUM_DVDD_PADS,
    parameter NUM_DVSS_PADS = `NUM_DVSS_PADS,

    // Power/ground pads for core
    parameter NUM_VDD_PADS = `NUM_VDD_PADS,
    parameter NUM_VSS_PADS = `NUM_VSS_PADS,

    // Signal pads
    parameter NUM_INPUT_PADS = `NUM_INPUT_PADS,
    parameter NUM_BIDIR_PADS = `NUM_BIDIR_PADS,
    parameter NUM_ANALOG_PADS = `NUM_ANALOG_PADS,
    parameter NUM_HV_PADS = `NUM_HV_PADS
    )(
    `ifdef USE_POWER_PINS
    inout  wire VDD,
    inout  wire VSS,
    inout  wire DVDD,
    inout  wire DVSS,
    `endif

    inout  wire clk_PAD,
    inout  wire rst_n_PAD,

    inout  wire [NUM_INPUT_PADS-1:0] input_PAD,
    inout  wire [NUM_BIDIR_PADS-1:0] bidir_PAD,

    inout  wire [NUM_ANALOG_PADS-1:0] analog_PAD
    `ifdef SLOT_1X1
    , inout  wire [NUM_HV_PADS-1:0] hv_PAD
    `endif
);

    wire clk_PAD2CORE;
    wire rst_n_PAD2CORE;

    wire [NUM_INPUT_PADS-1:0] input_PAD2CORE;
    wire [NUM_INPUT_PADS-1:0] input_CORE2PAD_PU;
    wire [NUM_INPUT_PADS-1:0] input_CORE2PAD_PD;

    wire [NUM_BIDIR_PADS-1:0] bidir_PAD2CORE;
    wire [NUM_BIDIR_PADS-1:0] bidir_CORE2PAD;
    wire [NUM_BIDIR_PADS-1:0] bidir_CORE2PAD_OE;
    wire [NUM_BIDIR_PADS-1:0] bidir_CORE2PAD_CS;
    wire [NUM_BIDIR_PADS-1:0] bidir_CORE2PAD_SL;
    wire [NUM_BIDIR_PADS-1:0] bidir_CORE2PAD_IE;
    wire [NUM_BIDIR_PADS-1:0] bidir_CORE2PAD_PU;
    wire [NUM_BIDIR_PADS-1:0] bidir_CORE2PAD_PD;

    // In the foundry pads, the I/O and
    // core voltage domains are shorted
    `ifdef USE_POWER_PINS
    `ifdef PAD_gf180mcu_fd_io
    assign VDD = DVDD;
    assign VSS = DVSS;
    `endif
    `endif

    // Power/ground pad instances
    generate
    for (genvar i=0; i<NUM_DVDD_PADS; i++) begin : dvdd_pads
        (* keep *)
        `gf180mcu_xxx_io__dvdd pad (
            `ifdef USE_POWER_PINS
            .DVDD   (DVDD),
            .DVSS   (DVSS),
            .VDD    (VDD),
            .VSS    (VSS)
            `endif
        );
    end
    for (genvar i=0; i<NUM_DVSS_PADS; i++) begin : dvss_pads
        (* keep *)
        `gf180mcu_xxx_io__dvss pad (
            `ifdef USE_POWER_PINS
            .DVDD   (DVDD),
            .DVSS   (DVSS),
            .VDD    (VDD),
            .VSS    (VSS)
            `endif
        );
    end
    for (genvar i=0; i<NUM_VDD_PADS; i++) begin : vdd_pads
        (* keep *)
        `gf180mcu_xxx_io__vdd pad (
            `ifdef USE_POWER_PINS
            .DVDD   (DVDD),
            .DVSS   (DVSS),
            .VDD    (VDD),
            .VSS    (VSS)
            `endif
        );
    end
    for (genvar i=0; i<NUM_VSS_PADS; i++) begin : vss_pads
        (* keep *)
        `gf180mcu_xxx_io__vss pad (
            `ifdef USE_POWER_PINS
            .DVDD   (DVDD),
            .DVSS   (DVSS),
            .VDD    (VDD),
            .VSS    (VSS)
            `endif
        );
    end
    endgenerate

    // Signal IO pad instances

    // Schmitt trigger (south 1: CLK)
    `gf180mcu_xxx_io__in_s clk_pad (
        `ifdef USE_POWER_PINS
        .DVDD   (DVDD),
        .DVSS   (DVSS),
        .VDD    (VDD),
        .VSS    (VSS),
        `endif

        .Y      (clk_PAD2CORE),
        .PAD    (clk_PAD),

        .PU     (1'b0),
        .PD     (1'b0)
    );

    // Normal input (south 2: RST_N)
    `gf180mcu_xxx_io__in_c rst_n_pad (
        `ifdef USE_POWER_PINS
        .DVDD   (DVDD),
        .DVSS   (DVSS),
        .VDD    (VDD),
        .VSS    (VSS),
        `endif

        .Y      (rst_n_PAD2CORE),
        .PAD    (rst_n_PAD),

        .PU     (1'b0),
        .PD     (1'b0)
    );

    generate
    for (genvar i=0; i<NUM_INPUT_PADS; i++) begin : inputs
        (* keep *)
        `gf180mcu_xxx_io__in_c pad (
            `ifdef USE_POWER_PINS
            .DVDD   (DVDD),
            .DVSS   (DVSS),
            .VDD    (VDD),
            .VSS    (VSS),
            `endif

            .Y      (input_PAD2CORE[i]),
            .PAD    (input_PAD[i]),

            .PU     (input_CORE2PAD_PU[i]),
            .PD     (input_CORE2PAD_PD[i])
        );
    end
    endgenerate

`ifdef SLOT_1X1
    // Custom Run 3 1x1 signal padring (floorplan/pads.csv):
    // Keep exact template positional instance names so librelane/slots/slot_1x1.yaml
    // and scripts/board_pinmap.py map 1-to-1 to the 74 COB bond pads.
    `ifdef USE_POWER_PINS
    `define PAD_PG_PORTS .DVDD(DVDD), .DVSS(DVSS), .VDD(VDD), .VSS(VSS),
    `else
    `define PAD_PG_PORTS
    `endif

    `define INST_BIDIR_PAD(INST_NAME, IDX) \
        (* keep *) `gf180mcu_xxx_io__bi_24t INST_NAME ( \
            `PAD_PG_PORTS \
            .A   (bidir_CORE2PAD[IDX]), \
            .OE  (bidir_CORE2PAD_OE[IDX]), \
            .Y   (bidir_PAD2CORE[IDX]), \
            .PAD (bidir_PAD[IDX]), \
            .CS  (bidir_CORE2PAD_CS[IDX]), \
            .SL  (bidir_CORE2PAD_SL[IDX]), \
            .IE  (bidir_CORE2PAD_IE[IDX]), \
            .PU  (bidir_CORE2PAD_PU[IDX]), \
            .PD  (bidir_CORE2PAD_PD[IDX]) \
        );

    `define INST_ANALOG_PAD(INST_NAME, IDX) \
        (* keep *) `gf180mcu_xxx_io__asig_5p0 INST_NAME ( \
            `PAD_PG_PORTS \
            .ASIG5V (analog_PAD[IDX]) \
        );

    `define INST_BARE_HV_PAD(INST_NAME, IDX) \
        (* keep *) gf180mcu_ws_ip__bare_hv_pad INST_NAME ( \
            `PAD_PG_PORTS \
            .PAD (hv_PAD[IDX]) \
        );

    `define INST_VPP_HV_PAD_DW2PS(INST_NAME, IDX) \
        (* keep *) gf180mcu_ws_ip__vpp_hv_pad_dw2ps INST_NAME ( \
            `PAD_PG_PORTS \
            .PAD (hv_PAD[IDX]) \
        );

    // 15 digital bidirectional pads (gf180mcu_fd_io__bi_24t)
    // South: south 3..8 (RO_OUT, READY, SPI_SCLK, SPI_MOSI, SPI_MISO, CS_N_AF)
    `INST_BIDIR_PAD(\bidir[0].pad ,  0)
    `INST_BIDIR_PAD(\bidir[1].pad ,  1)
    `INST_BIDIR_PAD(\bidir[2].pad ,  2)
    `INST_BIDIR_PAD(\bidir[3].pad ,  3)
    `INST_BIDIR_PAD(\bidir[4].pad ,  4)
    `INST_BIDIR_PAD(\bidir[5].pad ,  5)
    // South: south 10..15 (CS_N_EF, CS_N_AUX, CS_N_SEL, CS_N_RF, BUSY_AF, 1 spare)
    `INST_BIDIR_PAD(\bidir[6].pad ,  6)
    `INST_BIDIR_PAD(\bidir[7].pad ,  7)
    `INST_BIDIR_PAD(\bidir[8].pad ,  8)
    `INST_BIDIR_PAD(\bidir[9].pad ,  9)
    `INST_BIDIR_PAD(\bidir[10].pad , 10)
    `INST_BIDIR_PAD(\bidir[11].pad , 11)
    // North: north 11 (1 spare)
    `INST_BIDIR_PAD(\bidir[32].pad , 12)

    // 20 analog & guarded measurement-bus pads (0..3.3 V safe on gf180mcu_fd_io__asig_5p0)
    // North template analog positions: north 2 (F1), north 1 (S1)
    `INST_ANALOG_PAD(\analog[0].pad , 0)
    `INST_ANALOG_PAD(\analog[1].pad , 1)
    // East 0..3.3 V bias/current analog positions: east 7 (VCLAMP), east 8 (IREF)
    `INST_ANALOG_PAD(\bidir[18].pad , 2)
    `INST_ANALOG_PAD(\bidir[19].pad , 3)
    // North retyped guarded bus positions: north 10 (GUARD), north 8..3 (S4, F4, S3, F3, S2, F2)
    `INST_ANALOG_PAD(\bidir[33].pad , 4)
    `INST_ANALOG_PAD(\bidir[34].pad , 5)
    `INST_ANALOG_PAD(\bidir[35].pad , 6)
    `INST_ANALOG_PAD(\bidir[36].pad , 7)
    `INST_ANALOG_PAD(\bidir[37].pad , 8)
    `INST_ANALOG_PAD(\bidir[38].pad , 9)
    `INST_ANALOG_PAD(\bidir[39].pad , 10)
    // East 0..3.3 V charge-pump / antifuse supplies & ground return:
    // east 13..16 (PUMP_PGOOD, LEG_VDD, VDDL, VSS_ANALOG)
    `INST_ANALOG_PAD(\bidir[22].pad , 11)
    `INST_ANALOG_PAD(\bidir[23].pad , 12)
    `INST_ANALOG_PAD(\bidir[24].pad , 13)
    `INST_ANALOG_PAD(\bidir[25].pad , 14)
    // North-East 0..3.3 V Region I/II/III plate-line returns:
    // north 12 (PLG_I), north 14 (PLG_II), north 16 (PLG_III)
    `INST_ANALOG_PAD(\bidir[31].pad , 15)
    `INST_ANALOG_PAD(\bidir[29].pad , 16)
    `INST_ANALOG_PAD(\bidir[27].pad , 17)
    // South-East 0..3.3 V current-ADC bias & current input:
    // south 16 (ADC_VBIAS), south 17 (ADC_IN)
    `INST_ANALOG_PAD(\bidir[12].pad , 18)
    `INST_ANALOG_PAD(\bidir[13].pad , 19)

    // 9 above-3.3 V pads (no D3 clamp to 3.3 V DVDD):
    // - east 3 (VPP): gf180mcu_ws_ip__vpp_hv_pad_dw2ps (bare HV pad + diode_dw2ps_06v0
    //   negative-polarity junction to VSS substrate; #14, gf180-antifuse#797)
    // - east 4..6 (VDDH_I..III), east 11..12 (VPROG, PUMP_OUT), north 13/15/17 (BLG_I_MON/II/III):
    //   gf180mcu_ws_ip__bare_hv_pad (dw2ps dropped on PUMP_OUT per gf180-charge-pump#293)
    `INST_VPP_HV_PAD_DW2PS(\bidir[14].pad , 0)
    `INST_BARE_HV_PAD(\bidir[15].pad , 1)
    `INST_BARE_HV_PAD(\bidir[16].pad , 2)
    `INST_BARE_HV_PAD(\bidir[17].pad , 3)
    `INST_BARE_HV_PAD(\bidir[20].pad , 4)
    `INST_BARE_HV_PAD(\bidir[21].pad , 5)
    `INST_BARE_HV_PAD(\bidir[30].pad , 6)
    `INST_BARE_HV_PAD(\bidir[28].pad , 7)
    `INST_BARE_HV_PAD(\bidir[26].pad , 8)

    `undef INST_VPP_HV_PAD_DW2PS
    `undef INST_BARE_HV_PAD
    `undef INST_ANALOG_PAD
    `undef INST_BIDIR_PAD
    `undef PAD_PG_PORTS
`else
    generate
    for (genvar i=0; i<NUM_BIDIR_PADS; i++) begin : bidir
        (* keep *)
        `gf180mcu_xxx_io__bi_24t pad (
            `ifdef USE_POWER_PINS
            .DVDD   (DVDD),
            .DVSS   (DVSS),
            .VDD    (VDD),
            .VSS    (VSS),
            `endif

            .A      (bidir_CORE2PAD[i]),
            .OE     (bidir_CORE2PAD_OE[i]),
            .Y      (bidir_PAD2CORE[i]),
            .PAD    (bidir_PAD[i]),

            .CS     (bidir_CORE2PAD_CS[i]),
            .SL     (bidir_CORE2PAD_SL[i]),
            .IE     (bidir_CORE2PAD_IE[i]),

            .PU     (bidir_CORE2PAD_PU[i]),
            .PD     (bidir_CORE2PAD_PD[i])
        );
    end
    endgenerate

    generate
    for (genvar i=0; i<NUM_ANALOG_PADS; i++) begin : analog
        (* keep *)
        `gf180mcu_xxx_io__asig_5p0 pad (
            `ifdef USE_POWER_PINS
            .DVDD   (DVDD),
            .DVSS   (DVSS),
            .VDD    (VDD),
            .VSS    (VSS),
            `endif
            .ASIG5V (analog_PAD[i])
        );
    end
    endgenerate
`endif

    // Core design

    chip_core #(
        .NUM_INPUT_PADS  (NUM_INPUT_PADS),
        .NUM_BIDIR_PADS  (NUM_BIDIR_PADS),
        .NUM_ANALOG_PADS (NUM_ANALOG_PADS),
        .NUM_HV_PADS     (NUM_HV_PADS)
    ) i_chip_core (
        `ifdef USE_POWER_PINS
        .VDD        (VDD),
        .VSS        (VSS),
        `endif

        .clk        (clk_PAD2CORE),
        .rst_n      (rst_n_PAD2CORE),

        .input_in   (input_PAD2CORE),
        .input_pu   (input_CORE2PAD_PU),
        .input_pd   (input_CORE2PAD_PD),

        .bidir_in   (bidir_PAD2CORE),
        .bidir_out  (bidir_CORE2PAD),
        .bidir_oe   (bidir_CORE2PAD_OE),
        .bidir_cs   (bidir_CORE2PAD_CS),
        .bidir_sl   (bidir_CORE2PAD_SL),
        .bidir_ie   (bidir_CORE2PAD_IE),
        .bidir_pu   (bidir_CORE2PAD_PU),
        .bidir_pd   (bidir_CORE2PAD_PD),

        .analog     (analog_PAD)
        `ifdef SLOT_1X1
        , .hv       (hv_PAD)
        `endif
    );

    // Do not remove, necessary for tapeout
    (* keep *) gf180mcu_ws_ip__qrcode_id qrcode_id ();
    (* keep *) gf180mcu_ws_ip__shuttle_id shuttle_id ();
    (* keep *) gf180mcu_ws_ip__project_id project_id ();
    (* keep *) gf180mcu_ws_ip__marker marker ();

    // Padring corner-only chip art (0.00 mm^2 core area consumed):
    // NW corner: reworked wafer.space logo (171 x 142 um, 164.8 x 137.5 um drawn metal);
    // NE corner: triangular 118-tile calibration swatch inside corner marker pocket (176 x 176 um);
    // SE corner (1x1): Two AM Logic owl mark (166 x 122 um, 159.7 x 115.8 um drawn metal, +55% over A.2)
    (* keep *) gf180_chip_art__wafer_space_171 wafer_space_logo ();
    `ifdef SLOT_1X1
    (* keep *) gf180_chip_art__corner_swatch corner_swatch ();
    (* keep *) gf180_chip_art__owl_166 owl_logo ();
    `endif

endmodule

`default_nettype wire

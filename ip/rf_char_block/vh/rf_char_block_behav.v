// SPDX-License-Identifier: Apache-2.0
// Behavioral RTL simulation model for P2b `rf_char_block` (`540.000 x 560.000 um`).
// Upstream: https://github.com/2AMLogic/gf180-rf-char@33eb2368ae6b0924177c1e6b1c81cc67a290a2e7.
`timescale 1ns/1ps
`default_nettype none

module rf_char_block (
`ifdef USE_POWER_PINS
    inout  wire VDD,
    inout  wire VSS,
`endif
    inout  wire ms_m2_fp,
    inout  wire ms_m2_sp,
    inout  wire ms_m2_fn,
    inout  wire ms_m2_sn,
    inout  wire ms_m3_fp,
    inout  wire ms_m3_sp,
    inout  wire ms_m3_fn,
    inout  wire ms_m3_sn,
    inout  wire ms_m4_fp,
    inout  wire ms_m4_sp,
    inout  wire ms_m4_fn,
    inout  wire ms_m4_sn,
    inout  wire ms_m5_fp,
    inout  wire ms_m5_sp,
    inout  wire ms_m5_fn,
    inout  wire ms_m5_sn,
    inout  wire mc_m2_af,
    inout  wire mc_m2_as,
    inout  wire mc_m2_bs,
    inout  wire mc_m2_bf,
    inout  wire mc_m3_af,
    inout  wire mc_m3_as,
    inout  wire mc_m3_bs,
    inout  wire mc_m3_bf,
    inout  wire mc_m4_af,
    inout  wire mc_m4_as,
    inout  wire mc_m4_bs,
    inout  wire mc_m4_bf,
    inout  wire mc_m5_af,
    inout  wire mc_m5_as,
    inout  wire mc_m5_bs,
    inout  wire mc_m5_bf,
    inout  wire mim10_top,
    inout  wire mim25_top,
    inout  wire def_mim_bot,
    inout  wire def_mim_top,
    output wire ro6v0_out,
    input  wire ro6v0_en,
    output wire ro3v3_out,
    input  wire ro3v3_en,
    input  wire cbcm_phi1,
    input  wire cbcm_phi2,
    inout  wire F1,
    inout  wire S1,
    inout  wire S2,
    inout  wire F2,
    inout  wire F3,
    inout  wire S3,
    inout  wire S4,
    inout  wire F4,
    inout  wire GUARD,
    inout  wire GUARD_SENSE
);
    // Behavioral 21-stage ring oscillators:
    //   - `ro3v3_out`: 10 ns half-period -> 50.0 MHz when `ro3v3_en === 1'b1`
    //   - `ro6v0_out`: 20 ns half-period -> 25.0 MHz when `ro6v0_en === 1'b1`
    reg ro3_clk = 1'b0;
    reg ro6_clk = 1'b0;

    always #10 ro3_clk = (ro3v3_en === 1'b1) ? ~ro3_clk : 1'b0;
    always #20 ro6_clk = (ro6v0_en === 1'b1) ? ~ro6_clk : 1'b0;

    assign ro3v3_out = (ro3v3_en === 1'b1) ? ro3_clk : 1'b0;
    assign ro6v0_out = (ro6v0_en === 1'b1) ? ro6_clk : 1'b0;

    wire _unused_cbcm = &{1'b0, cbcm_phi1, cbcm_phi2};
endmodule

`default_nettype wire

// SPDX-License-Identifier: Apache-2.0
// Behavioral RTL simulation model for P2b `rf_char_block` v2 (`1400.000 x 2200.000 um`).
// Upstream: https://github.com/2AMLogic/gf180-rf-char@6e249314c78dbf61d65b18e56f84b8cfcfdbb4d3.
`timescale 1ns/1ps
`default_nettype none

module rf_char_block (
`ifdef USE_POWER_PINS
    inout  wire       VDD,
    inout  wire       VSS,
`endif
    inout  wire       ms_m2_fp,
    inout  wire       ms_m2_sp,
    inout  wire       ms_m2_fn,
    inout  wire       ms_m2_sn,
    inout  wire       ms_m3_fp,
    inout  wire       ms_m3_sp,
    inout  wire       ms_m3_fn,
    inout  wire       ms_m3_sn,
    inout  wire       ms_m4_fp,
    inout  wire       ms_m4_sp,
    inout  wire       ms_m4_fn,
    inout  wire       ms_m4_sn,
    inout  wire       ms_m5_fp,
    inout  wire       ms_m5_sp,
    inout  wire       ms_m5_fn,
    inout  wire       ms_m5_sn,
    inout  wire       mc_m2_af,
    inout  wire       mc_m2_as,
    inout  wire       mc_m2_bs,
    inout  wire       mc_m2_bf,
    inout  wire       mc_m3_af,
    inout  wire       mc_m3_as,
    inout  wire       mc_m3_bs,
    inout  wire       mc_m3_bf,
    inout  wire       mc_m4_af,
    inout  wire       mc_m4_as,
    inout  wire       mc_m4_bs,
    inout  wire       mc_m4_bf,
    inout  wire       mc_m5_af,
    inout  wire       mc_m5_as,
    inout  wire       mc_m5_bs,
    inout  wire       mc_m5_bf,
    inout  wire       mim10_top,
    inout  wire       mim25_top,
    inout  wire       def_mim_bot,
    inout  wire       def_mim_top,
    inout  wire       def_go3_top,
    inout  wire       def_go6_top,
    output wire       ro3v3_out,
    input  wire       ro3v3_en,
    output wire       ro6v0_out,
    input  wire       ro6v0_en,
    input  wire       meas_en,
    input  wire [7:0] dut_sel,
    inout  wire       v_bias_s,
    inout  wire       v_cbcm_dut,
    inout  wire       v_cbcm_ref,
    inout  wire       r_ppoly_a,
    inout  wire       r_ppoly_b,
    inout  wire       r_1k_a,
    inout  wire       r_1k_b,
    output wire       rf_osc_out,
    inout  wire       t3v_gm_d,
    inout  wire       t3v_gm_g,
    inout  wire       t6v_gm_d,
    inout  wire       t6v_gm_g,
    input  wire       cal_en,
    inout  wire       v_sub_bias,
    inout  wire       sub_det_out,
    inout  wire       v_ctrl,
    inout  wire       gm_rep_d,
    inout  wire       gm_rep_g,
    input  wire       cbcm_phi1,
    input  wire       cbcm_phi2,
    inout  wire       F1,
    inout  wire       S1,
    inout  wire       S2,
    inout  wire       F2,
    inout  wire       F3,
    inout  wire       S3,
    inout  wire       S4,
    inout  wire       F4,
    inout  wire       GUARD,
    inout  wire       GUARD_SENSE
);
    // Behavioral oscillators:
    //   - `ro3v3_out`:  10 ns half-period -> 50.0 MHz when `ro3v3_en === 1'b1`
    //   - `ro6v0_out`:  20 ns half-period -> 25.0 MHz when `ro6v0_en === 1'b1`
    //   - `rf_osc_out`: 8 ns half-period -> 62.5 MHz direct (`dut_sel[5]==0`) or
    //                   15.625 MHz `/4` prescaled (`dut_sel[5]==1`) when `meas_en && !dut_sel[7]`
    reg       ro3_clk = 1'b0;
    reg       ro6_clk = 1'b0;
    reg       rf_raw_clk = 1'b0;
    reg [1:0] rf_div4_q = 2'b00;

    wire osc_bank_active = (meas_en === 1'b1) && (dut_sel[7] === 1'b0);

    always #10 ro3_clk    = (ro3v3_en === 1'b1) ? ~ro3_clk : 1'b0;
    always #20 ro6_clk    = (ro6v0_en === 1'b1) ? ~ro6_clk : 1'b0;
    always #8  rf_raw_clk = osc_bank_active ? ~rf_raw_clk : 1'b0;

    always @(posedge rf_raw_clk or negedge osc_bank_active) begin
        if (!osc_bank_active) begin
            rf_div4_q <= 2'b00;
        end else begin
            rf_div4_q <= rf_div4_q + 2'd1;
        end
    end

    assign ro3v3_out  = (ro3v3_en === 1'b1) ? ro3_clk : 1'b0;
    assign ro6v0_out  = (ro6v0_en === 1'b1) ? ro6_clk : 1'b0;
    assign rf_osc_out = osc_bank_active ? ((dut_sel[5] === 1'b1) ? rf_div4_q[1] : rf_raw_clk) : 1'b0;

    wire _unused_ctrl = &{1'b0, cal_en, dut_sel[6], dut_sel[4:0], cbcm_phi1, cbcm_phi2};
endmodule

`default_nettype wire

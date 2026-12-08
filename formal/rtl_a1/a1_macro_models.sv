// SPDX-License-Identifier: Apache-2.0
// Formal macro boundary models for Release A.1 `chip_core` verification:
//   - `antifuse_macro`: models exact 2-FF `rst_s` + 2-FF `cs_n -> cs_1 -> cs_2`
//     synchronizer driving `miso_oe = ~cs_2` & `miso = miso_r & ~cs_2` from
//     `antifuse_spi_regs`, with unconstrained `busy` / `miso_r`.
//   - `efuse_otp_ctrl`: models `~rst`-gated `prog_strobe`, `row_sel`, `col_sel`,
//     `sense_en`, `busy` protection from `efuse_otp_ctrl`.
//   - `efuse_otp_array`, `charge_pump_5v_compact_macro`, `rf_char_block`:
//     blackbox macro boundaries with unconstrained outputs.

`default_nettype none

module antifuse_macro (
    input  wire clk,
    input  wire rst_n,
    input  wire sclk,
    input  wire mosi,
    output wire miso,
    output wire miso_oe,
    input  wire cs_n,
    output wire busy,
    input  wire VPP,
    input  wire VDDH_I,
    input  wire VDDH_II,
    input  wire VDDH_III,
    input  wire VCLAMP,
    input  wire IREF,
    input  wire LEG_VDD,
    input  wire VDDL,
    input  wire VSS_ANALOG,
    input  wire PLG_I,
    input  wire BLG_I_MON,
    input  wire PLG_II,
    input  wire BLG_II,
    input  wire PLG_III,
    input  wire BLG_III
);
    logic rs1, rst_s;
    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            rs1   <= 1'b0;
            rst_s <= 1'b0;
        end else begin
            rs1   <= 1'b1;
            rst_s <= rs1;
        end
    end

    logic cs_1, cs_2, sclk_q, mosi_q;
    always_ff @(posedge clk or negedge rst_s) begin
        if (!rst_s) begin
            cs_1   <= 1'b1;
            cs_2   <= 1'b1;
            sclk_q <= 1'b0;
            mosi_q <= 1'b0;
        end else begin
            cs_1   <= cs_n;
            cs_2   <= cs_1;
            sclk_q <= sclk;
            mosi_q <= mosi;
        end
    end

    assign miso_oe = ~cs_2;
    assign miso    = mosi_q & ~cs_2;
    assign busy    = sclk_q & ~cs_2;
endmodule

module efuse_otp_ctrl (
    input  wire        clk,
    input  wire        rst,
    input  wire [7:0]  addr,
    input  wire        prog_en,
    input  wire        rd_en,
    input  wire        sense_in,
    output wire        prog_strobe,
    output wire [31:0] row_sel,
    output wire [7:0]  col_sel,
    output wire        sense_en,
    output wire        dout,
    output wire        busy
);
    logic prog_q, sense_q, dout_q;
    logic [31:0] row_q;
    logic [7:0]  col_q;
    always_ff @(posedge clk) begin
        if (rst) begin
            prog_q  <= 1'b0;
            sense_q <= 1'b0;
            dout_q  <= 1'b0;
            row_q   <= 32'h0000_0000;
            col_q   <= 8'h00;
        end else begin
            prog_q  <= prog_en & ~rd_en;
            sense_q <= rd_en;
            dout_q  <= sense_in;
            row_q   <= (32'h0000_0001 << addr[7:3]);
            col_q   <= (8'h01 << addr[2:0]);
        end
    end
    assign prog_strobe = prog_q  & ~rst;
    assign row_sel     = row_q   & {32{~rst}};
    assign col_sel     = col_q   & {8{~rst}};
    assign sense_en    = sense_q & ~rst;
    assign dout        = dout_q;
    assign busy        = (prog_q | sense_q) & ~rst;
endmodule

module efuse_otp_array (
    input  wire        VPROG,
    input  wire        clk,
    input  wire        sense_en,
    input  wire        prog_strobe,
    input  wire [31:0] row_sel,
    input  wire [7:0]  col_sel,
    output wire        sense_out
);
    assign sense_out = sense_en & row_sel[0] & col_sel[0];
endmodule

module charge_pump_5v_compact_macro (
    input  wire en,
    input  wire vout,
    output wire pgood
);
    assign pgood = en;
endmodule

module charge_pump_load_macro (
    input  wire       PUMP_OUT,
    input  wire [5:0] load_sel
);
    wire _unused = &{1'b0, PUMP_OUT, load_sel};
endmodule

module rf_char_block (
    input  wire       ms_m2_fp, ms_m2_sp, ms_m2_fn, ms_m2_sn,
    input  wire       ms_m3_fp, ms_m3_sp, ms_m3_fn, ms_m3_sn,
    input  wire       ms_m4_fp, ms_m4_sp, ms_m4_fn, ms_m4_sn,
    input  wire       ms_m5_fp, ms_m5_sp, ms_m5_fn, ms_m5_sn,
    input  wire       mc_m2_af, mc_m2_as, mc_m2_bs, mc_m2_bf,
    input  wire       mc_m3_af, mc_m3_as, mc_m3_bs, mc_m3_bf,
    input  wire       mc_m4_af, mc_m4_as, mc_m4_bs, mc_m4_bf,
    input  wire       mc_m5_af, mc_m5_as, mc_m5_bs, mc_m5_bf,
    input  wire       mim10_top, mim25_top, def_mim_bot, def_mim_top,
    input  wire       def_go3_top, def_go6_top,
    output wire       ro6v0_out,
    input  wire       ro6v0_en,
    output wire       ro3v3_out,
    input  wire       ro3v3_en,
    input  wire       meas_en,
    input  wire [7:0] dut_sel,
    input  wire       v_bias_s, v_cbcm_dut, v_cbcm_ref,
    input  wire       r_ppoly_a, r_ppoly_b, r_1k_a, r_1k_b,
    output wire       rf_osc_out,
    input  wire       t3v_gm_d, t3v_gm_g, t6v_gm_d, t6v_gm_g,
    input  wire       cal_en,
    input  wire       v_sub_bias, sub_det_out, v_ctrl, gm_rep_d, gm_rep_g,
    input  wire       cbcm_phi1,
    input  wire       cbcm_phi2,
    input  wire       F1, S1, S2, F2, F3, S3, S4, F4, GUARD, GUARD_SENSE
);
    assign ro6v0_out  = ro6v0_en & cbcm_phi2;
    assign ro3v3_out  = ro3v3_en & cbcm_phi1;
    assign rf_osc_out = meas_en & ~dut_sel[7] & (dut_sel[0] ^ cal_en);
endmodule

module yield_mismatch_char_block (
    input  wire       CLK,
    input  wire       RST_N,
    input  wire [9:0] ADDR,
    input  wire       MEAS_EN,
    input  wire       RO_EN,
    input  wire       RO_READ,
    input  wire [3:0] PDN_LOAD_EN,
    output wire       RO_OUT,
    output wire       READY,
    input  wire       S1, F1, F2, S2, F3, S3, F4, S4, GUARD
);
    wire _unused = &{1'b0, CLK, PDN_LOAD_EN, S1, F1, F2, S2, F3, S3, F4, S4, GUARD};
    assign RO_OUT = RO_EN & RO_READ & ADDR[0];
    assign READY  = RST_N & (MEAS_EN | RO_EN | RO_READ) & (ADDR != 10'd0);
endmodule

module cryo_char_block (
    input  wire       CLK,
    input  wire       RST_N,
    input  wire [9:0] ADDR,
    input  wire       MEAS_EN,
    input  wire       RO_EN,
    input  wire       RO_READ,
    output wire       RO_OUT,
    output wire       READY,
    input  wire       S1, F1, F2, S2, F3, S3, F4, S4, GUARD
);
    assign RO_OUT = RO_EN & ADDR[0];
    assign READY  = RST_N & (MEAS_EN | RO_EN | RO_READ) & (ADDR != 10'd0);
endmodule

module current_adc_macro (
    input  wire i_in,
    input  wire vbias,
    input  wire rst_sw,
    input  wire range_r2,
    input  wire comp_clk,
    output wire comp_out,
    output wire comp_outb
);
    assign comp_out  = ~rst_sw & comp_clk & range_r2;
    assign comp_outb = ~comp_out;
endmodule

`default_nettype wire

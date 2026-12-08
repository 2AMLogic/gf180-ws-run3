// SPDX-License-Identifier: Apache-2.0
// Formal macro boundary models for Release A.2 full 6-block `chip_core` verification:
//   1. `antifuse_macro`               (P1a antifuse OTP)
//   2. `current_adc_macro`            (P1b virtual-ground current-integrating ADC)
//   3. `cryo_char_block`              (P2a device & ring-oscillator characterization)
//   4. `rf_char_block`                (P2b RF characterization & 3.3V/6.0V ROs)
//   5. `charge_pump_5v_compact_macro` (P3 high-voltage charge pump)
//   6. `efuse_otp_ctrl` + `efuse_otp_array` (P4 2x2 eFuse OTP demonstrator)
//
// Passive analog/HV pins are typed `input wire` for Yosys `write_smt2` compatibility
// while preserving exact module and port names of the physical macro views.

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
    assign busy    = (sclk_q ^ VPP) & rst_s;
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
    // Models the NOR SR latch inside `comparator_dut`: cleared when `comp_clk`
    // pulses during `rst_sw == 1`, and able to trip to either 0 or 1 during
    // integration (`rst_sw == 0`) based on unconstrained analog stimuli.
    logic comp_latch_q;
    always_ff @(posedge comp_clk or posedge rst_sw) begin
        if (rst_sw) begin
            comp_latch_q <= 1'b0;
        end else begin
            comp_latch_q <= i_in ^ vbias ^ range_r2;
        end
    end
    assign comp_out  = comp_latch_q;
    assign comp_outb = ~comp_latch_q;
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
    input  wire       S1,
    input  wire       F1,
    input  wire       F2,
    input  wire       S2,
    input  wire       F3,
    input  wire       S3,
    input  wire       F4,
    input  wire       S4,
    input  wire       GUARD
);
    wire        ro_read_b;
    wire [63:0] bank_enable;
    wire [15:0] member_enable;
    wire [63:0] bank_enable_b;
    wire [15:0] member_enable_b;
    wire [7:0]  ring_enable;
    wire [7:0]  ro_clk_model = {S4, F4, S3, F3, S2, F2, S1, F1} ^ {8{GUARD}};

    cryo_char_ctrl i_cryo_ctrl (
        .clk             (CLK),
        .rst_n           (RST_N),
        .meas_en         (MEAS_EN),
        .ro_en           (RO_EN),
        .ro_read         (RO_READ),
        .addr            (ADDR),
        .ro_clk          (ro_clk_model),
        .ready           (READY),
        .ro_out          (RO_OUT),
        .ro_read_b       (ro_read_b),
        .bank_enable     (bank_enable),
        .member_enable   (member_enable),
        .bank_enable_b   (bank_enable_b),
        .member_enable_b (member_enable_b),
        .ring_enable     (ring_enable)
    );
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

`default_nettype wire

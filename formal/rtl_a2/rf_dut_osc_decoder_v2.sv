// SPDX-License-Identifier: Apache-2.0
//
// rf_dut_osc_decoder_v2 & rf_sel_decoder_v2_top:
//   Expanded Release A.2 256-code (`dut_sel[7:0]`) DUT switch & 32-channel oscillator
//   gating / post-divider mux model paired with `src/rf_sel_reg.sv` (`CS_N_RF`).
//
//   Verifies across all 256 `dut_sel[7:0]` codes (`0x00..0xFF`):
//     1. `dut_sw_onehot[255:0]` activates at most ONE Kelvin/CBCM DUT branch when
//        `meas_en && !cal_en`, opens all 256 DUT switches when `!meas_en || cal_en`,
//        and is strictly mutually exclusive with calibration switch `cal_sw_en`.
//     2. `osc32_en_onehot[31:0]` enables at most ONE of the 32 on-macro RF oscillators
//        (`15` RF-T K=1 delay rings, `8` RF-TL line rings, `6` RF-L LC oscillators,
//        `1` RF-V varactor LC, and `2` 3.3V/6.0V reference rings) when
//        `(ro3v3_en || ro6v0_en) && (dut_sel[7:6] == 2'b00)`, silencing all 32
//        oscillators when `!ro3v3_en && !ro6v0_en` or outside the oscillator page.
//     3. `rf_osc_mux32` + `/4` prescaler (`dut_sel[5]`) forwards strictly the single
//        enabled oscillator channel and outputs `0` whenever no oscillator is enabled.

`default_nettype none

module rf_dut_osc_decoder_v2 (
    input  wire         clk,
    input  wire         rst_n,
    input  wire         meas_en,
    input  wire         ro3v3_en,
    input  wire         ro6v0_en,
    input  wire         cal_en,
    input  wire [7:0]   dut_sel,
    input  wire [31:0]  osc_raw_in,

    output wire [255:0] dut_sw_onehot,
    output wire         cal_sw_en,
    output wire [31:0]  osc32_en_onehot,
    output wire         prescale_div4_sel,
    output wire         rf_osc_out
);
    wire dut_gate    = rst_n && meas_en && !cal_en;
    assign cal_sw_en = rst_n && meas_en && cal_en;

    assign dut_sw_onehot = dut_gate ? (256'd1 << dut_sel) : 256'd0;

    wire osc_bank_active    = rst_n && (ro3v3_en || ro6v0_en) && (dut_sel[7:6] == 2'b00);
    assign prescale_div4_sel = osc_bank_active && dut_sel[5];
    assign osc32_en_onehot  = osc_bank_active ? (32'd1 << dut_sel[4:0]) : 32'd0;

    // Post-divider 32:1 digital mux (`rf_osc_mux32`) + `/4` 2-stage prescaler (`rf_div2_stage x2`)
    wire [31:0] gated_osc = osc_raw_in & osc32_en_onehot;
    wire        mux32_y   = gated_osc[dut_sel[4:0]];

    logic [1:0] div4_q;
    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            div4_q <= 2'b00;
        end else if (!osc_bank_active) begin
            div4_q <= 2'b00;
        end else if (mux32_y) begin
            div4_q <= div4_q + 2'd1;
        end
    end

    assign rf_osc_out = osc_bank_active ? (prescale_div4_sel ? div4_q[1] : mux32_y) : 1'b0;
endmodule

module rf_sel_decoder_v2_top (
    input  wire         clk,
    input  wire         rst_n,
    input  wire         spi_sclk,
    input  wire         spi_mosi,
    input  wire         spi_cs_n,
    input  wire [31:0]  osc_raw_in,

    output wire         miso_o,
    output wire         miso_oe,
    output wire         meas_en_o,
    output wire         ro3v3_en_o,
    output wire         ro6v0_en_o,
    output wire         cal_en_o,
    output wire [7:0]   dut_sel_o,
    output wire [255:0] dut_sw_onehot,
    output wire         cal_sw_en,
    output wire [31:0]  osc32_en_onehot,
    output wire         prescale_div4_sel,
    output wire         rf_osc_out
);
    rf_sel_reg i_rf_sel_reg (
        .clk        (clk),
        .rst_n      (rst_n),
        .spi_sclk   (spi_sclk),
        .spi_mosi   (spi_mosi),
        .spi_cs_n   (spi_cs_n),
        .miso_o     (miso_o),
        .miso_oe    (miso_oe),
        .meas_en_o  (meas_en_o),
        .ro3v3_en_o (ro3v3_en_o),
        .ro6v0_en_o (ro6v0_en_o),
        .cal_en_o   (cal_en_o),
        .dut_sel_o  (dut_sel_o)
    );

    rf_dut_osc_decoder_v2 i_decoder_v2 (
        .clk               (clk),
        .rst_n             (rst_n),
        .meas_en           (meas_en_o),
        .ro3v3_en          (ro3v3_en_o),
        .ro6v0_en          (ro6v0_en_o),
        .cal_en            (cal_en_o),
        .dut_sel           (dut_sel_o),
        .osc_raw_in        (osc_raw_in),
        .dut_sw_onehot     (dut_sw_onehot),
        .cal_sw_en         (cal_sw_en),
        .osc32_en_onehot   (osc32_en_onehot),
        .prescale_div4_sel (prescale_div4_sel),
        .rf_osc_out        (rf_osc_out)
    );
endmodule

`default_nettype wire

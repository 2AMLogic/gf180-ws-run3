// SPDX-License-Identifier: Apache-2.0
// Behavioral RTL simulation model for `current_adc_macro` (224 x 196 um, GF180MCU-D).
`default_nettype none

module current_adc_macro (
`ifdef USE_POWER_PINS
    inout  wire VDD,
    inout  wire VSS,
`endif
    inout  wire i_in,
    input  wire vbias,
    input  wire rst_sw,
    input  wire range_r2,
    input  wire comp_clk,
    output wire comp_out,
    output wire comp_outb
);
    logic [3:0] ramp_cnt_q = 4'd0;
    logic       comp_q     = 1'b0;

    wire _unused = &{1'b0, i_in, vbias, range_r2};

    always @(posedge comp_clk or posedge rst_sw) begin
        if (rst_sw) begin
            ramp_cnt_q <= 4'd0;
            comp_q     <= 1'b0;
        end else begin
            if (ramp_cnt_q < 4'd4) begin
                ramp_cnt_q <= ramp_cnt_q + 4'd1;
            end else begin
                comp_q <= 1'b1;
            end
        end
    end

    assign comp_out  = comp_q;
    assign comp_outb = ~comp_q;
endmodule

`default_nettype wire

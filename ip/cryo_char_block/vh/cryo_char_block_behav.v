// SPDX-License-Identifier: Apache-2.0
// Behavioral RTL simulation model for cryo_char_block v2 (3048 x 1700 um, 45/45 macros, CUT_PATHS=0, 28 boundary pins).
`default_nettype none

module cryo_char_block (
`ifdef USE_POWER_PINS
    inout  wire       VDD,
    inout  wire       VSS,
`endif
    input  wire       CLK,
    input  wire       RST_N,
    input  wire [9:0] ADDR,
    input  wire       MEAS_EN,
    input  wire       RO_EN,
    input  wire       RO_READ,
    output wire       RO_OUT,
    output wire       READY,
    inout  wire       S1,
    inout  wire       F1,
    inout  wire       F2,
    inout  wire       S2,
    inout  wire       F3,
    inout  wire       S3,
    inout  wire       F4,
    inout  wire       S4,
    inout  wire       GUARD
);
    logic [1:0] ro_div_q;
    always_ff @(posedge CLK or negedge RST_N) begin
        if (!RST_N) begin
            ro_div_q <= 2'b00;
        end else if (RO_EN && (ADDR != 10'd0)) begin
            ro_div_q <= ro_div_q + 2'd1;
        end else begin
            ro_div_q <= 2'b00;
        end
    end

    assign RO_OUT = RO_EN ? ro_div_q[1] : 1'b0;
    assign READY  = RST_N && (MEAS_EN || RO_EN || RO_READ) && (ADDR != 10'd0);
endmodule

`default_nettype wire

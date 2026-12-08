// SPDX-License-Identifier: Apache-2.0
// Blackbox Verilog macro model for `efuse_otp_array` (32 rows x 8 cols = 256 bits).
`default_nettype none
(* blackbox *)
module efuse_otp_array (
`ifdef USE_POWER_PINS
    inout  wire        VDD,
    inout  wire        VSS,
`endif
    inout  wire        VPROG,
    input  wire [31:0] row_sel,
    input  wire [7:0]  col_sel,
    input  wire        prog_strobe,
    input  wire        sense_en,
    input  wire        clk,
    output wire        sense_out
);
endmodule
`default_nettype wire

// SPDX-License-Identifier: Apache-2.0
// Blackbox Verilog macro model for `efuse_otp_ctrl` (32 rows x 8 cols = 256 bits, AW=8).
`default_nettype none
(* blackbox *)
module efuse_otp_ctrl (
`ifdef USE_POWER_PINS
    inout  wire              VDD,
    inout  wire              VSS,
`endif
    input  wire              clk,
    input  wire              rst,
    input  wire [7:0]       addr,
    input  wire              prog_en,
    input  wire              rd_en,
    input  wire              sense_in,
    output wire              prog_strobe,
    output wire [31:0]     row_sel,
    output wire [7:0]     col_sel,
    output wire              sense_en,
    output wire              dout,
    output wire              busy
);
endmodule
`default_nettype wire

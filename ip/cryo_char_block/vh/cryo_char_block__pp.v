// SPDX-License-Identifier: Apache-2.0
// Powered blackbox Verilog model for cryo_char_block v1 (3048 x 1000 um, 28 boundary pins).
`default_nettype none

(* blackbox *)
module cryo_char_block (
    inout  wire       VDD,
    inout  wire       VSS,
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
endmodule

`default_nettype wire

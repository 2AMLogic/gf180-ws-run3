// SPDX-License-Identifier: Apache-2.0
// Blackbox Verilog model for cryo_char_block v2 (3048 x 1700 um, all 45/45 macros,
// 28 boundary pins including Decision 0005 RO_READ, CUT_PATHS = 0: all 386 codes active).
(* blackbox *)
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
endmodule

// SPDX-License-Identifier: Apache-2.0
(* blackbox *)
module efuse_otp_array (
    inout  wire        VDD,
    inout  wire        VPROG,
    inout  wire        VSS,
    input  wire [31:0] row_sel,
    input  wire [7:0]  col_sel,
    input  wire        prog_strobe,
    input  wire        sense_en,
    input  wire        clk,
    output wire        sense_out
);
endmodule

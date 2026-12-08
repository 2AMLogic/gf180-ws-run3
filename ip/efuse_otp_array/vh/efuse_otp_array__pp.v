// SPDX-License-Identifier: Apache-2.0
(* blackbox *)
module efuse_otp_array (
    inout  wire       vdd33,
    inout  wire       vss,
    inout  wire       vprog,
    input  wire       clk,
    input  wire       sense_en,
    input  wire       prog_strobe,
    input  wire [1:0] row_sel,
    input  wire [1:0] col_sel,
    output wire       sense_out
);
endmodule

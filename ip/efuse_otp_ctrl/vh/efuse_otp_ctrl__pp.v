// SPDX-License-Identifier: Apache-2.0
(* blackbox *)
module efuse_otp_ctrl (
    inout  wire        VDD,
    inout  wire        VSS,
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
endmodule

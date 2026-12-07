// SPDX-License-Identifier: Apache-2.0
(* blackbox *)
module efuse_otp_ctrl (
`ifdef USE_POWER_PINS
    inout  wire       VDD,
    inout  wire       VSS,
`endif
    input  wire       clk,
    input  wire       rst,
    input  wire [1:0] addr,
    input  wire       prog_en,
    input  wire       rd_en,
    input  wire       sense_in,
    output wire       prog_strobe,
    output wire [1:0] row_sel,
    output wire [1:0] col_sel,
    output wire       sense_en,
    output wire       dout,
    output wire       busy
);
endmodule

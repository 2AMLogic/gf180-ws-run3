// SPDX-License-Identifier: Apache-2.0
// Pad-free antifuse core macro blackbox for LibreLane / OpenROAD integration.
`default_nettype none

(* blackbox *)
module antifuse_macro (
`ifdef USE_POWER_PINS
    inout  wire VDD,
    inout  wire VSS,
`endif
    input  wire clk,
    input  wire rst_n,
    input  wire sclk,
    input  wire mosi,
    output wire miso,
    output wire miso_oe,
    input  wire cs_n,
    output wire busy,
    inout  wire VPP,
    inout  wire VDDH_I,
    inout  wire VDDH_II,
    inout  wire VDDH_III,
    inout  wire VCLAMP,
    inout  wire IREF,
    inout  wire LEG_VDD,
    inout  wire VDDL,
    inout  wire VSS_ANALOG,
    inout  wire PLG_I,
    inout  wire BLG_I_MON,
    inout  wire PLG_II,
    inout  wire BLG_II,
    inout  wire PLG_III,
    inout  wire BLG_III
);
endmodule

`default_nettype wire

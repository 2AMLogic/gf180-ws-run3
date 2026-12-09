// SPDX-License-Identifier: Apache-2.0
// LibreLane blackbox Verilog stub for `trng_entropy_macro` (246.4 x 196 um, GF180MCU-D 5.0 V `06v0`).
`default_nettype none

(* blackbox *)
module trng_entropy_macro (
`ifdef USE_POWER_PINS
    inout  wire VDD,
    inout  wire VSS,
`endif
    input  wire rst_n,
    input  wire ring1_en,
    input  wire ring2_en,
    input  wire sample_clk,
    output wire raw_bit,
    output wire ring1_osc_o,
    output wire ring2_osc_o
);
endmodule

`default_nettype wire

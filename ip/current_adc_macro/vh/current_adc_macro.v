// SPDX-License-Identifier: Apache-2.0
// LibreLane blackbox Verilog stub for `current_adc_macro` (224 x 196 um, GF180MCU-D).
// Pad-free analog virtual-ground integrator + R1/R2 MIM bank + pinned comparator_dut.
(* blackbox *)
module current_adc_macro (
`ifdef USE_POWER_PINS
    inout  wire VDD,
    inout  wire VSS,
`endif
    inout  wire i_in,
    input  wire vbias,
    input  wire rst_sw,
    input  wire range_r2,
    input  wire comp_clk,
    output wire comp_out,
    output wire comp_outb
);
endmodule

// SPDX-License-Identifier: Apache-2.0
// Pad-free charge_pump_5v_compact_macro blackbox for LibreLane / OpenROAD integration.
`default_nettype none

(* blackbox *)
module charge_pump_5v_compact_macro (
`ifdef USE_POWER_PINS
    inout  wire vdd,
    inout  wire vss,
`endif
    input  wire en,
    inout  wire vout,
    output wire pgood
);
endmodule

`default_nettype wire

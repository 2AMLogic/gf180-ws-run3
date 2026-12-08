// SPDX-License-Identifier: Apache-2.0
`default_nettype none
module charge_pump_load_macro (
`ifdef USE_POWER_PINS
    inout  wire       VDD,
    inout  wire       VSS,
`endif
    inout  wire       PUMP_OUT,
    input  wire [5:0] load_sel
);
    wire _unused = &{1'b0, load_sel};
endmodule
`default_nettype wire

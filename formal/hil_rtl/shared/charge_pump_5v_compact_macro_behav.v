// SPDX-License-Identifier: Apache-2.0
// Behavioral RTL simulation model for P3 `charge_pump_5v_compact_macro` (`558.430 x 978.120 um`).
// Upstream: https://github.com/2AMLogic/gf180-charge-pump@9fc926c1c646817ac487e5a736f42dd57213be54 (`PR #323`).
`timescale 1ns/1ps
`default_nettype none

module charge_pump_5v_compact_macro (
`ifdef USE_POWER_PINS
    inout  wire vdd,
    inout  wire vss,
`endif
    input  wire en,
    inout  wire vout,
    output wire pgood
);
    reg pgood_r = 1'b0;

    always @(en) begin
        if (en === 1'b1) begin
            pgood_r <= #320 1'b1;
        end else begin
            pgood_r <= 1'b0;
        end
    end

    assign pgood = pgood_r;
endmodule

`default_nettype wire

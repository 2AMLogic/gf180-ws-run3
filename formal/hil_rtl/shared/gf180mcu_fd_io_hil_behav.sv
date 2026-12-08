// SPDX-License-Identifier: Apache-2.0
//
// 4-state GF180MCU Padring I/O & Wafer.space HV/Artwork Behavioral Models for
// Zero-Mock Full-Chip HIL Co-Simulation (`iverilog -g2012` / `vvp`).

`timescale 1ns/1ps
`default_nettype none

module gf180mcu_fd_io__dvdd (); endmodule
module gf180mcu_fd_io__dvss (); endmodule

module gf180mcu_fd_io__in_s (
    inout  wire PAD,
    input  wire PU,
    input  wire PD,
    output wire Y
);
    bufif1 (pull0, pull1) u_pu (PAD, 1'b1, PU);
    bufif1 (pull0, pull1) u_pd (PAD, 1'b0, PD);
    assign Y = (PAD === 1'b1) ? 1'b1 : 1'b0;
endmodule

module gf180mcu_fd_io__in_c (
    inout  wire PAD,
    input  wire PU,
    input  wire PD,
    output wire Y
);
    bufif1 (pull0, pull1) u_pu (PAD, 1'b1, PU);
    bufif1 (pull0, pull1) u_pd (PAD, 1'b0, PD);
    assign Y = (PAD === 1'b1) ? 1'b1 : 1'b0;
endmodule

module gf180mcu_fd_io__bi_24t (
    input  wire A,
    input  wire OE,
    output wire Y,
    inout  wire PAD,
    input  wire CS,
    input  wire SL,
    input  wire IE,
    input  wire PU,
    input  wire PD
);
    wire _unused = CS ^ SL;
    bufif1 (strong0, strong1) u_drv (PAD, A, OE);
    bufif1 (pull0,   pull1)   u_pu  (PAD, 1'b1, PU & ~OE);
    bufif1 (pull0,   pull1)   u_pd  (PAD, 1'b0, PD & ~OE);
    assign Y = IE ? ((PAD === 1'b1) ? 1'b1 : 1'b0) : 1'b0;
endmodule

module gf180mcu_fd_io__asig_5p0 (
    inout wire ASIG5V
);
endmodule

module gf180mcu_ws_ip__bare_hv_pad (
    inout wire PAD
);
endmodule

module gf180mcu_ws_ip__vpp_hv_pad_dw2ps (
    inout wire PAD
);
endmodule

module gf180mcu_ws_ip__logo (); endmodule
module gf180mcu_ws_ip__qrcode_id (); endmodule
module gf180mcu_ws_ip__shuttle_id (); endmodule
module gf180mcu_ws_ip__project_id (); endmodule
module gf180mcu_ws_ip__marker (); endmodule
module gf180_chip_art__wafer_space_171 (); endmodule
module gf180_chip_art__corner_swatch (); endmodule
module gf180_chip_art__owl_166 (); endmodule

`default_nettype wire

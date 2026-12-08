// SPDX-License-Identifier: Apache-2.0
//
// GF180MCU Padring IO, Artwork, and TRNG Boundary Models for Top-Level `chip_top`
// Yosys + Z3 Formal Verification (`SPI_MISO` `bidir[4]` contention/tri-state `OEN`,
// `ADDR[9:0]` LSB->MSB framing exactness, and `cbcm_phi1`/`cbcm_phi2` non-overlap).

`default_nettype none

module gf180mcu_fd_io__dvdd (); endmodule
module gf180mcu_fd_io__dvss (); endmodule

module gf180mcu_fd_io__in_s (
    input  wire PAD,
    input  wire PU,
    input  wire PD,
    output wire Y
);
    wire _unused = PU ^ PD;
    assign Y = PAD;
endmodule

module gf180mcu_fd_io__in_c (
    input  wire PAD,
    input  wire PU,
    input  wire PD,
    output wire Y
);
    wire _unused = PU ^ PD;
    assign Y = PAD;
endmodule

module gf180mcu_fd_io__bi_24t (
    input  wire A,
    input  wire OE,
    output wire Y,
    input  wire PAD,
    input  wire CS,
    input  wire SL,
    input  wire IE,
    input  wire PU,
    input  wire PD
);
    (* keep = 1 *) wire oen_active_low = ~OE;
    (* keep = 1 *) wire drv_data       = OE ? A : 1'b0;
    (* keep = 1 *) wire iddq_safe      = ~(PU & PD) & ~(OE & (PU | PD)) & (IE == ~OE);
    wire _unused = CS ^ SL ^ IE ^ oen_active_low ^ drv_data ^ iddq_safe;
    assign Y = PAD;
endmodule

module gf180mcu_fd_io__asig_5p0 (
    input wire ASIG5V
);
    wire _unused = ASIG5V;
endmodule

module gf180mcu_ws_ip__bare_hv_pad (
    input wire PAD
);
    wire _unused = PAD;
endmodule

module gf180mcu_ws_ip__vpp_hv_pad_dw2ps (
    input wire PAD
);
    wire _unused = PAD;
endmodule

module gf180mcu_ws_ip__qrcode_id (); endmodule
module gf180mcu_ws_ip__shuttle_id (); endmodule
module gf180mcu_ws_ip__project_id (); endmodule
module gf180mcu_ws_ip__marker (); endmodule
module gf180_chip_art__wafer_space_171 (); endmodule
module gf180_chip_art__corner_swatch (); endmodule
module gf180_chip_art__owl_166 (); endmodule

module trng_nist_ctrl (
    input  wire       clk,
    input  wire       rst_n,
    input  wire [6:0] addr,
    input  wire [7:0] wdata,
    input  wire       we,
    input  wire       re,
    output wire [7:0] rdata,
    output wire       macro_rst_n,
    output wire       ring1_en,
    output wire       ring2_en,
    output wire       sample_clk,
    input  wire       raw_bit
);
    logic en_q;
    always_ff @(posedge clk) begin
        if (!rst_n) begin
            en_q <= 1'b1;
        end else if (we && (addr[3:0] == 4'h0)) begin
            en_q <= wdata[0];
        end
    end
    assign macro_rst_n = rst_n;
    assign ring1_en    = en_q;
    assign ring2_en    = en_q;
    assign sample_clk  = clk;
    assign rdata       = (addr[3:0] == 4'hF) ? 8'h90 : {7'b0, raw_bit ^ re};
endmodule

`default_nettype wire

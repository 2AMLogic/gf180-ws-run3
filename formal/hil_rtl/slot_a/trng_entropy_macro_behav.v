// SPDX-License-Identifier: Apache-2.0
// Behavioral simulation model for `trng_entropy_macro` (246.4 x 196 um, GF180MCU-D 5.0 V `06v0`).
// Models two independent, coprime/incommensurate free-running ring oscillators with thermal-jitter
// LFSR perturbation, XOR combination, and the on-macro 2-FF `sample_clk` / `rst_n` synchronizer.
`timescale 1ns/1ps
`default_nettype none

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
    logic r1_q = 1'b0;
    logic r2_q = 1'b0;
    logic [31:0] j1_lfsr = 32'h9E37_79B9;
    logic [31:0] j2_lfsr = 32'h85EB_CA6B;

    // Ring 1 (~25.6 MHz nominal, 19.5 ns +/- jitter half-period when `ring1_en == 1`)
    always begin
        if (ring1_en === 1'b1) begin
            j1_lfsr = {j1_lfsr[30:0], j1_lfsr[31] ^ j1_lfsr[21] ^ j1_lfsr[1] ^ j1_lfsr[0]};
            #(19.1 + (j1_lfsr[2:0] * 0.11));
            if (ring1_en === 1'b1) r1_q = ~r1_q;
        end else begin
            r1_q = 1'b0;
            @(posedge ring1_en);
        end
    end

    // Ring 2 (~16.4 MHz nominal, 30.5 ns +/- jitter half-period when `ring2_en == 1`)
    always begin
        if (ring2_en === 1'b1) begin
            j2_lfsr = {j2_lfsr[30:0], j2_lfsr[31] ^ j2_lfsr[27] ^ j2_lfsr[2] ^ j2_lfsr[0]};
            #(29.8 + (j2_lfsr[2:0] * 0.17));
            if (ring2_en === 1'b1) r2_q = ~r2_q;
        end else begin
            r2_q = 1'b0;
            @(posedge ring2_en);
        end
    end

    assign ring1_osc_o = ring1_en ? r1_q : 1'b0;
    assign ring2_osc_o = ring2_en ? r2_q : 1'b0;

    wire xo = ring1_osc_o ^ ring2_osc_o;

    // On-macro 2-FF `sample_clk` / `rst_n` synchronizer (`DR-0014`)
    logic meta_q;
    logic sync_q;
    logic [31:0] sample_jitter_q = 32'hD1B5_4A35;

    always @(posedge sample_clk or negedge rst_n) begin
        if (!rst_n) begin
            meta_q <= 1'b0;
            sync_q <= 1'b0;
        end else begin
            if (ring1_en || ring2_en) begin
                sample_jitter_q <= {sample_jitter_q[30:0],
                    sample_jitter_q[31] ^ sample_jitter_q[21] ^ sample_jitter_q[1] ^ sample_jitter_q[0] ^ xo};
                meta_q <= xo ^ sample_jitter_q[0] ^ (ring1_en & j1_lfsr[0]) ^ (ring2_en & j2_lfsr[0]);
            end else begin
                meta_q <= 1'b0;
            end
            sync_q <= meta_q;
        end
    end

    assign raw_bit = sync_q;
endmodule

`default_nettype wire

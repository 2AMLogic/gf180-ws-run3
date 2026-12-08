// SPDX-License-Identifier: Apache-2.0
// Cycle-accurate behavioral RTL simulation model for yield_mismatch_char_block
// matching the physical synchronous 1-CLK break-before-make controller & /1024 RO mux.
`default_nettype none

module yield_mismatch_char_block (
`ifdef USE_POWER_PINS
    inout  wire       VDD,
    inout  wire       VSS,
`endif
    input  wire       CLK,
    input  wire       RST_N,
    input  wire [9:0] ADDR,
    input  wire       MEAS_EN,
    input  wire       RO_EN,
    input  wire       RO_READ,
    input  wire [3:0] PDN_LOAD_EN,
    output wire       RO_OUT,
    output wire       READY,
    inout  wire       S1,
    inout  wire       F1,
    inout  wire       F2,
    inout  wire       S2,
    inout  wire       F3,
    inout  wire       S3,
    inout  wire       F4,
    inout  wire       S4,
    inout  wire       GUARD
);
    wire _unused = &{1'b0, PDN_LOAD_EN};

    logic [9:0] addr_q;
    always_ff @(posedge CLK or negedge RST_N) begin
        if (!RST_N) begin
            addr_q <= 10'd0;
        end else begin
            addr_q <= ADDR;
        end
    end

    wire valid_kelv = ((addr_q >= 10'd16) && (addr_q <= 10'd143))
                   || ((addr_q >= 10'd160) && (addr_q <= 10'd163))
                   || (addr_q == 10'd510)
                   || (addr_q == 10'd511);

    wire kelv_rn = RST_N && MEAS_EN;
    logic kelv_en_q;
    always_ff @(posedge CLK or negedge kelv_rn) begin
        if (!kelv_rn) begin
            kelv_en_q <= 1'b0;
        end else begin
            kelv_en_q <= (addr_q == ADDR) && valid_kelv;
        end
    end

    wire ro_hit   = RST_N && (ADDR >= 10'd480) && (ADDR <= 10'd487);
    wire ro_ready = ro_hit && (RO_EN || RO_READ);

    logic [1:0] ro_div_q;
    always_ff @(posedge CLK or negedge RST_N) begin
        if (!RST_N) begin
            ro_div_q <= 2'b00;
        end else if (ro_hit && RO_EN) begin
            ro_div_q <= ro_div_q + 2'd1;
        end else begin
            ro_div_q <= 2'b00;
        end
    end

    assign RO_OUT = (ro_hit && RO_EN && RO_READ) ? ro_div_q[1] : 1'b0;
    assign READY  = kelv_en_q || ro_ready;
endmodule

`default_nettype wire

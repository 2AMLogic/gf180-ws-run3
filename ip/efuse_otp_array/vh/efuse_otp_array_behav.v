// SPDX-License-Identifier: Apache-2.0
// Behavioral 32x8 (256-bit) eFuse OTP array model for RTL simulation (`cocotb`).
// Models irreversible poly-fuse blow (`0 -> 1`) when `prog_strobe` is held high
// for >= 80 consecutive `clk` cycles with valid one-hot `row_sel[31:0]` and `col_sel[7:0]`,
// and clocked sense-amplifier readout (`sense_out`) when `sense_en` is high.
`default_nettype none

module efuse_otp_array (
`ifdef USE_POWER_PINS
    inout  wire        VDD,
    inout  wire        VSS,
`endif
    inout  wire        VPROG,
    input  wire [31:0] row_sel,
    input  wire [7:0]  col_sel,
    input  wire        prog_strobe,
    input  wire        sense_en,
    input  wire        clk,
    output reg         sense_out
);
    reg [255:0] blown = 256'd0;
    integer     prog_cycles = 0;

    function automatic [5:0] onehot32_idx(input [31:0] v);
        integer k;
        integer cnt;
        reg [5:0] hit;
        begin
            cnt = 0;
            hit = 6'd0;
            for (k = 0; k < 32; k = k + 1) begin
                if (v[k]) begin
                    cnt = cnt + 1;
                    hit = k[5:0];
                end
            end
            onehot32_idx = (cnt == 1) ? hit : 6'h3F;
        end
    endfunction

    function automatic [3:0] onehot8_idx(input [7:0] v);
        begin
            case (v)
                8'b0000_0001: onehot8_idx = 4'd0;
                8'b0000_0010: onehot8_idx = 4'd1;
                8'b0000_0100: onehot8_idx = 4'd2;
                8'b0000_1000: onehot8_idx = 4'd3;
                8'b0001_0000: onehot8_idx = 4'd4;
                8'b0010_0000: onehot8_idx = 4'd5;
                8'b0100_0000: onehot8_idx = 4'd6;
                8'b1000_0000: onehot8_idx = 4'd7;
                default:      onehot8_idx = 4'hF;
            endcase
        end
    endfunction

    wire [5:0] r_idx = onehot32_idx(row_sel);
    wire [3:0] c_idx = onehot8_idx(col_sel);
    wire       sel_valid = (r_idx < 6'd32) && (c_idx < 4'd8);
    wire [7:0] bit_idx = {r_idx[4:0], c_idx[2:0]};

    always @(posedge clk) begin
        if (prog_strobe && sel_valid) begin
            prog_cycles <= prog_cycles + 1;
            if (prog_cycles + 1 >= 80) begin
                blown[bit_idx] <= 1'b1;
            end
        end else begin
            prog_cycles <= 0;
        end

        if (sense_en && sel_valid) begin
            sense_out <= blown[bit_idx];
        end else if (!sense_en) begin
            sense_out <= 1'b0;
        end
    end
endmodule

`default_nettype wire

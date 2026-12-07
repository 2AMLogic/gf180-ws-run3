// SPDX-License-Identifier: Apache-2.0
// Behavioral 2x2 eFuse OTP array model for RTL simulation (`cocotb`).
// Models irreversible poly-fuse blow (`0 -> 1`) when `prog_strobe` is held high
// for >= 80 consecutive `clk` cycles with valid one-hot `row_sel` and `col_sel`,
// and clocked sense-amplifier readout (`sense_out`) when `sense_en` is high.
`default_nettype none

module efuse_otp_array (
`ifdef USE_POWER_PINS
    inout  wire       vdd33,
    inout  wire       vss,
`endif
    inout  wire       vprog,
    input  wire       clk,
    input  wire       sense_en,
    input  wire       prog_strobe,
    input  wire [1:0] row_sel,
    input  wire [1:0] col_sel,
    output reg        sense_out
);
    reg [3:0] blown = 4'b0000;
    integer   prog_cycles = 0;

    wire row_valid = (row_sel == 2'b01) || (row_sel == 2'b10);
    wire col_valid = (col_sel == 2'b01) || (col_sel == 2'b10);
    wire [1:0] bit_idx = {row_sel[1], col_sel[1]};

    always @(posedge clk) begin
        if (prog_strobe && row_valid && col_valid) begin
            prog_cycles <= prog_cycles + 1;
            if (prog_cycles + 1 >= 80) begin
                blown[bit_idx] <= 1'b1;
            end
        end else begin
            prog_cycles <= 0;
        end

        if (sense_en && row_valid && col_valid) begin
            sense_out <= blown[bit_idx];
        end else if (!sense_en) begin
            sense_out <= 1'b0;
        end
    end
endmodule

`default_nettype wire

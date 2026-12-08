// SPDX-License-Identifier: Apache-2.0
//
// Interactive pin-edge co-simulation harness around full 74-pad `chip_top`.
// Communicates over stdin/stdout with `scripts/run_digital_twin_hil.py`:
//   P <clk_en> <rst_n> <oe_hex4> <drv_hex4> -> drive pins, step 3 CLK cycles if clk_en, reply 5-char pin status
//   C <ncyc>                                -> advance <ncyc> CLK periods while counting RO_OUT rising edges
//   S                                       -> sample 4-state pad monitors without advancing CLK
//   Q                                       -> finish cleanly

`timescale 1ns/1ps
`default_nettype none

`include "generated_defines.svh"
`include "slot_defines.svh"

module chip_top_hil_tb;
    localparam integer HALF_CLK_NS = 20;  // 25 MHz die clock (40 ns period)

    reg clk_en_q = 1'b0;
    reg clk_reg  = 1'b0;
    reg rst_n_q  = 1'b0;

    reg [`NUM_BIDIR_PADS-1:0] bidir_oe_q  = {`NUM_BIDIR_PADS{1'b0}};
    reg [`NUM_BIDIR_PADS-1:0] bidir_drv_q = {`NUM_BIDIR_PADS{1'b0}};

    wire clk_pad_net   = clk_en_q ? clk_reg : 1'b0;
    wire rst_n_pad_net = rst_n_q;

    wire [`NUM_INPUT_PADS-1:0]  input_pad_net;
    wire [`NUM_BIDIR_PADS-1:0]  bidir_pad_net;
    wire [`NUM_ANALOG_PADS-1:0] analog_pad_net;
    wire [`NUM_HV_PADS-1:0]     hv_pad_net;

    genvar gi;
    generate
        for (gi = 0; gi < `NUM_BIDIR_PADS; gi = gi + 1) begin : gen_bi_host
            assign bidir_pad_net[gi] = bidir_oe_q[gi] ? bidir_drv_q[gi] : 1'bz;
        end
    endgenerate

    chip_top i_chip_top (
        .clk_PAD    (clk_pad_net),
        .rst_n_PAD  (rst_n_pad_net),
        .input_PAD  (input_pad_net),
        .bidir_PAD  (bidir_pad_net),
        .analog_PAD (analog_pad_net),
        .hv_PAD     (hv_pad_net)
    );

    integer ro_edge_acc = 0;
    always @(posedge bidir_pad_net[0]) begin
        ro_edge_acc = ro_edge_acc + 1;
    end

    function [7:0] bit_to_char;
        input val;
        begin
            if (val === 1'b0)      bit_to_char = "0";
            else if (val === 1'b1) bit_to_char = "1";
            else if (val === 1'bz) bit_to_char = "z";
            else                   bit_to_char = "x";
        end
    endfunction

    task step_clk_cycles;
        input integer n;
        integer k;
        begin
            for (k = 0; k < n; k = k + 1) begin
                if (clk_en_q) begin
                    #(HALF_CLK_NS) clk_reg = 1'b1;
                    #(HALF_CLK_NS) clk_reg = 1'b0;
                end else begin
                    clk_reg = 1'b0;
                    #(2 * HALF_CLK_NS);
                end
            end
        end
    endtask

    task write_status;
        begin
            $write(
                "%c%c%c%c%c",
                bit_to_char(bidir_pad_net[4]),   // SPI_MISO (4-state: 0/1/z/x)
                bit_to_char(bidir_pad_net[0]),   // RO_OUT
                bit_to_char(bidir_pad_net[1]),   // READY
                bit_to_char(bidir_pad_net[10]),  // BUSY_AF
                bit_to_char(analog_pad_net[11])  // PUMP_PGOOD
            );
        end
    endtask

    reg [7:0] ch;
    reg [7:0] line_buf [0:255];
    integer nchars;
    integer pos;

    task getline;
        begin
            nchars = 0;
            ch = $fgetc(32'h80000000);
            while (ch != 8'h0A && ch != 8'hFF) begin
                if (ch != 8'h0D && nchars < 256) begin
                    line_buf[nchars] = ch;
                    nchars = nchars + 1;
                end
                ch = $fgetc(32'h80000000);
            end
        end
    endtask

    task skip_ws;
        begin
            while (pos < nchars && (line_buf[pos] == " " || line_buf[pos] == 9)) begin
                pos = pos + 1;
            end
        end
    endtask

    function integer read_dec;
        integer v;
        begin
            v = 0;
            while (pos < nchars && line_buf[pos] >= "0" && line_buf[pos] <= "9") begin
                v = v * 10 + (line_buf[pos] - "0");
                pos = pos + 1;
            end
            read_dec = v;
        end
    endfunction

    function integer hex_nibble;
        input [7:0] c0;
        begin
            if (c0 >= "0" && c0 <= "9")      hex_nibble = c0 - "0";
            else if (c0 >= "a" && c0 <= "f") hex_nibble = c0 - "a" + 10;
            else if (c0 >= "A" && c0 <= "F") hex_nibble = c0 - "A" + 10;
            else                             hex_nibble = 0;
        end
    endfunction

    function [15:0] read_hex16;
        reg [15:0] v;
        begin
            v = 16'h0000;
            while (pos < nchars && line_buf[pos] != " " && line_buf[pos] != 9) begin
                v = (v << 4) | hex_nibble(line_buf[pos]);
                pos = pos + 1;
            end
            read_hex16 = v;
        end
    endfunction

    integer arg_clk_en;
    integer arg_rst_n;
    reg [15:0] arg_oe;
    reg [15:0] arg_drv;
    integer arg_ncyc;

    initial begin
        #1;
        $write("READY\n");
        $fflush(32'h80000001);
        forever begin
            getline;
            if (nchars == 0 && ch == 8'hFF) begin
                $finish(0);
            end
            pos = 0;
            skip_ws;
            if (pos < nchars) begin
                if (line_buf[pos] == "Q") begin
                    $write("BYE\n");
                    $fflush(32'h80000001);
                    $finish(0);
                end else if (line_buf[pos] == "S") begin
                    #1;
                    write_status;
                    $write("\n");
                    $fflush(32'h80000001);
                end else if (line_buf[pos] == "P") begin
                    pos = pos + 1;
                    skip_ws; arg_clk_en = read_dec();
                    skip_ws; arg_rst_n  = read_dec();
                    skip_ws; arg_oe     = read_hex16();
                    skip_ws; arg_drv    = read_hex16();
                    clk_en_q    = (arg_clk_en != 0);
                    rst_n_q     = (arg_rst_n != 0);
                    bidir_oe_q  = arg_oe[`NUM_BIDIR_PADS-1:0];
                    bidir_drv_q = arg_drv[`NUM_BIDIR_PADS-1:0];
                    if (clk_en_q) begin
                        step_clk_cycles(3);
                    end else begin
                        #5;
                    end
                    write_status;
                    $write("\n");
                    $fflush(32'h80000001);
                end else if (line_buf[pos] == "C") begin
                    pos = pos + 1;
                    skip_ws; arg_ncyc = read_dec();
                    ro_edge_acc = 0;
                    if (arg_ncyc > 0) begin
                        step_clk_cycles(arg_ncyc);
                    end else begin
                        #1;
                    end
                    write_status;
                    $write(" %0d\n", ro_edge_acc);
                    $fflush(32'h80000001);
                end else begin
                    $write("ERR\n");
                    $fflush(32'h80000001);
                end
            end
        end
    end
endmodule

`default_nettype wire

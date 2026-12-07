// SPDX-License-Identifier: Apache-2.0
//
// Icarus Verilog line-protocol testbench wrapping `src/chip_core.sv` (Release
// A.0 digital spine: `sel_reg`, `spi_reg_bridge`, `cbcm_drive`, `freq_counter`)
// so `wsboard.rtl_model.RtlAuxSpine` can drive real cycle-accurate frames on
// `CS_N_AUX` (`F ...`) and `CS_N_SEL` (`S ...`) behind `FirmwareSimTransport`.

`timescale 1ns/1ps

module aux_spine_sim_tb;
  reg clk = 0;
  reg rst_n = 1;
  reg spi_sclk = 0;
  reg spi_mosi = 0;
  reg cs_n_aux = 1;
  reg cs_n_sel = 1;

  wire [11:0] input_pu;
  wire [11:0] input_pd;
  wire [14:0] bidir_in;
  wire [14:0] bidir_out;
  wire [14:0] bidir_oe;
  wire [14:0] bidir_cs;
  wire [14:0] bidir_sl;
  wire [14:0] bidir_ie;
  wire [14:0] bidir_pu;
  wire [14:0] bidir_pd;
  wire [17:0] analog_bus;
  wire [8:0]  hv_bus;

  assign bidir_in = {5'b00000, 1'b1, cs_n_sel, cs_n_aux, 2'b11, 1'b0, spi_mosi, spi_sclk, 2'b00};

  chip_core #(
    .NUM_INPUT_PADS(12),
    .NUM_BIDIR_PADS(15),
    .NUM_ANALOG_PADS(18),
    .NUM_HV_PADS(9)
  ) dut (
    .clk(clk),
    .rst_n(rst_n),
    .input_in(12'd0),
    .input_pu(input_pu),
    .input_pd(input_pd),
    .bidir_in(bidir_in),
    .bidir_out(bidir_out),
    .bidir_oe(bidir_oe),
    .bidir_cs(bidir_cs),
    .bidir_sl(bidir_sl),
    .bidir_ie(bidir_ie),
    .bidir_pu(bidir_pu),
    .bidir_pd(bidir_pd),
    .analog(analog_bus),
    .hv(hv_bus)
  );

  wire miso_o  = bidir_out[4];
  wire miso_oe = bidir_oe[4];

  integer half_clk_ns = 20;
  always #(half_clk_ns) clk <= ~clk;

  localparam PHASE_NS = 17;

  reg [7:0] c;
  reg [7:0] chars [0:255];
  reg [7:0] mosi [0:15];
  reg miso_bit [0:127];
  reg [7:0] value;
  reg target_sel;
  integer bad;
  integer nchars;
  integer pos;
  integer nbytes;
  integer nbits;
  integer i;
  integer b;
  integer clk_hz;
  integer sclk_hz;
  integer cs_ns;
  integer cycles;
  integer half_sclk_ns;
  integer nibble;

  task skip_spaces;
    begin
      while (pos < nchars && (chars[pos] == " " || chars[pos] == 9)) begin
        pos = pos + 1;
      end
    end
  endtask

  function integer read_int;
    integer v;
    begin
      v = 0;
      while (pos < nchars && chars[pos] >= "0" && chars[pos] <= "9") begin
        v = v * 10 + chars[pos] - "0";
        pos = pos + 1;
      end
      read_int = v;
    end
  endfunction

  function integer hex_value;
    input [7:0] ch;
    begin
      if (ch >= "0" && ch <= "9") begin
        hex_value = ch - "0";
      end else if (ch >= "a" && ch <= "f") begin
        hex_value = ch - "a" + 10;
      end else if (ch >= "A" && ch <= "F") begin
        hex_value = ch - "A" + 10;
      end else begin
        hex_value = -1;
      end
    end
  endfunction

  task getline;
    begin
      nchars = 0;
      c = $fgetc(32'h80000000);
      while (c != 8'h0A && c != 8'hFF) begin
        if (c != 8'h0D && nchars < 256) begin
          chars[nchars] = c;
          nchars = nchars + 1;
        end
        c = $fgetc(32'h80000000);
      end
    end
  endtask

  task pulse_reset;
    begin
      rst_n = 0;
      repeat (8) @(posedge clk);
      rst_n = 1;
      repeat (8) @(posedge clk);
    end
  endtask

  task frame;
    begin
      half_clk_ns = 500000000 / clk_hz;
      half_sclk_ns = 500000000 / sclk_hz;
      spi_sclk = 0;
      if (cs_ns > 0) begin
        @(posedge clk);
        #(PHASE_NS);
      end
      if (target_sel) begin
        cs_n_sel = 0;
      end else begin
        cs_n_aux = 0;
      end
      #(cs_ns);
      for (b = 0; b < nbits; b = b + 1) begin
        spi_mosi = (mosi[b / 8] >> (7 - (b % 8))) & 1;
        #(half_sclk_ns);
        spi_sclk = 1;
        miso_bit[b] = miso_oe ? miso_o : 1'bx;
        #(half_sclk_ns);
        spi_sclk = 0;
      end
      #(cs_ns);
      cs_n_aux = 1;
      cs_n_sel = 1;
      #(cs_ns);
    end
  endtask

  initial begin
    forever begin
      getline;
      if (c == 8'hFF) begin
        $finish;
      end
      pos = 0;
      skip_spaces;
      if (nchars == 0) begin
        $write("ERR EMPTY\n");
      end else if (chars[pos] == "Q" && pos == nchars - 1) begin
        $finish;
      end else if (chars[pos] == "R" && pos == nchars - 1) begin
        pulse_reset;
        $write("OK\n");
      end else if (chars[pos] == "C") begin
        pos = pos + 1;
        skip_spaces;
        clk_hz = read_int();
        skip_spaces;
        cycles = read_int();
        if (clk_hz == 0) begin
          $write("ERR BAD\n");
        end else begin
          half_clk_ns = 500000000 / clk_hz;
          repeat (cycles) @(posedge clk);
          $write("OK\n");
        end
      end else if (chars[pos] == "F" || chars[pos] == "S") begin
        target_sel = (chars[pos] == "S");
        pos = pos + 1;
        skip_spaces;
        clk_hz = read_int();
        skip_spaces;
        sclk_hz = read_int();
        skip_spaces;
        cs_ns = read_int();
        skip_spaces;
        nbytes = 0;
        bad = 0;
        while (pos < nchars && chars[pos] != " " && nbytes < 16) begin
          nibble = hex_value(chars[pos]);
          if (nibble < 0) begin
            bad = 1;
          end
          value = nibble << 4;
          pos = pos + 1;
          if (pos < nchars && chars[pos] != " ") begin
            nibble = hex_value(chars[pos]);
            if (nibble < 0) begin
              bad = 1;
            end
            value = value | nibble;
            pos = pos + 1;
          end
          mosi[nbytes] = bad ? 8'h00 : value;
          nbytes = nbytes + 1;
        end
        if (clk_hz == 0 || sclk_hz == 0 || bad != 0 || nbytes == 0) begin
          $write("ERR BAD\n");
        end else begin
          nbits = nbytes * 8;
          frame;
          $write("OK ");
          for (i = 0; i < nbytes; i = i + 1) begin
            value = {miso_bit[i * 8], miso_bit[i * 8 + 1], miso_bit[i * 8 + 2], miso_bit[i * 8 + 3],
                    miso_bit[i * 8 + 4], miso_bit[i * 8 + 5], miso_bit[i * 8 + 6], miso_bit[i * 8 + 7]};
            $write("%h", value);
          end
          $write("\n");
        end
      end else begin
        $write("ERR BAD\n");
      end
      $fflush(32'h80000001);
    end
  end

endmodule

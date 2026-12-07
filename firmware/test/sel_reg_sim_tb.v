// SPDX-License-Identifier: Apache-2.0

`timescale 1ns/1ps

module sel_reg_sim_tb;
  reg clk = 0;
  reg rst_n = 1;
  reg spi_sclk = 0;
  reg spi_mosi = 0;
  reg spi_cs_n = 1;
  wire miso_o;
  wire miso_oe;
  wire [9:0] addr_o;
  wire meas_en_o;
  wire ro_en_o;
  wire ro_read_o;

  sel_reg dut (
    .clk(clk),
    .rst_n(rst_n),
    .spi_sclk(spi_sclk),
    .spi_mosi(spi_mosi),
    .spi_cs_n(spi_cs_n),
    .miso_o(miso_o),
    .miso_oe(miso_oe),
    .addr_o(addr_o),
    .meas_en_o(meas_en_o),
    .ro_en_o(ro_en_o),
    .ro_read_o(ro_read_o)
  );

  integer half_clk_ns = 20;
  always #(half_clk_ns) clk <= ~clk;

  localparam PHASE_NS = 17;

  reg [7:0] c;
  reg [7:0] chars [0:255];
  reg [7:0] mosi [0:15];
  reg miso_bit [0:127];
  reg [7:0] value;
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
      spi_cs_n = 0;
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
      spi_cs_n = 1;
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
      end else if (chars[pos] == "R" && pos == nchars - 1) begin
        pulse_reset;
        $write("OK\n");
      end else if (chars[pos] == "F") begin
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

// SPDX-License-Identifier: Apache-2.0
//
// spi_reg_bridge: SPI mode-0 (CPOL = 0, CPHA = 0) 16-bit frame-to-register
// bridge for the shared on-die auxiliary / instrument bus (`CS_N_AUX`).
//
// Uses the exact 16-bit frame convention and 2-flop CDC synchronization of
// `src/sel_reg.sv` (#7):
//   - Frame: one CS_N-low window of 16 SPI_SCLK pulses, MSB first:
//       byte 0 (command): {RW, REG_ADDR[6:0]}   RW = 1 write, RW = 0 read
//       byte 1 (data):    write byte on MOSI, or read byte shifted out on MISO
//   - Write commits (`reg_we` 1-CLK pulse) on the CLK edge that recognizes the
//     16th SPI_SCLK rising edge; aborted frames (< 16 rising edges before CS_N
//     rises) and extra edges beyond the 16th never assert `reg_we`.
//   - Read captures `reg_rdata` at `REG_ADDR` and pulses `reg_re` for 1 CLK on
//     the CLK edge that recognizes the 8th SPI_SCLK rising edge (`RW == 0`),
//     then shifts the byte out MSB-first on the 8th..15th falling edges;
//     `miso_o` stays 0 during the command byte and throughout write frames, and
//     `miso_oe` is asserted only while the synchronized `CS_N` is low.

`default_nettype none

module spi_reg_bridge (
    input  wire       clk,        // die clock, 25 MHz
    input  wire       rst_n,      // synchronous active-low reset

    input  wire       spi_sclk,   // SPI_SCLK, asynchronous, at most CLK / 8
    input  wire       spi_mosi,   // SPI_MOSI, asynchronous
    input  wire       spi_cs_n,   // CS_N_AUX, asynchronous, active low
    output wire       miso_o,     // SPI_MISO data
    output wire       miso_oe,    // SPI_MISO output enable (0 = high-Z)

    output wire [6:0] reg_addr,   // 7-bit register address in CLK domain
    output wire [7:0] reg_wdata,  // write data byte in CLK domain
    output wire       reg_we,     // 1-CLK write pulse on 16th rising edge
    output wire       reg_re,     // 1-CLK read pulse on 8th rising edge (`RW == 0`)
    input  wire [7:0] reg_rdata   // combinational readback byte for reg_addr
);

    localparam [4:0] FRAME_RISING_EDGES = 5'd16;

    // Two-flop synchronizers for asynchronous serial-bus pads
    (* ASYNC_REG = "TRUE" *) logic sclk_meta, sclk_sync;
    (* ASYNC_REG = "TRUE" *) logic mosi_meta, mosi_sync;
    (* ASYNC_REG = "TRUE" *) logic cs_n_meta, cs_n_sync;

    always_ff @(posedge clk) begin
        if (!rst_n) begin
            sclk_meta <= 1'b0;
            sclk_sync <= 1'b0;
            mosi_meta <= 1'b0;
            mosi_sync <= 1'b0;
            cs_n_meta <= 1'b1;
            cs_n_sync <= 1'b1;
        end else begin
            sclk_meta <= spi_sclk;
            sclk_sync <= sclk_meta;
            mosi_meta <= spi_mosi;
            mosi_sync <= mosi_meta;
            cs_n_meta <= spi_cs_n;
            cs_n_sync <= cs_n_meta;
        end
    end

    logic sclk_prev;

    wire sclk_rise = sclk_sync & ~sclk_prev;
    wire sclk_fall = ~sclk_sync & sclk_prev;

    always_ff @(posedge clk) begin
        if (!rst_n) begin
            sclk_prev <= 1'b0;
        end else begin
            sclk_prev <= sclk_sync;
        end
    end

    // Frame shift/count state
    logic [4:0] bit_cnt;
    logic [6:0] rx_shift;
    logic [7:0] cmd_q;
    logic [7:0] rd_shift;
    logic       miso_q;

    wire [7:0] rx_byte    = {rx_shift[6:0], mosi_sync};
    wire       cmd_ready  = !cs_n_sync && sclk_rise && (bit_cnt == 5'd7);
    wire       rd_capture = cmd_ready && !rx_byte[7];
    wire       wr_commit  = !cs_n_sync && sclk_rise && (bit_cnt == 5'd15) && cmd_q[7];

    assign reg_addr  = cmd_ready ? rx_byte[6:0] : cmd_q[6:0];
    assign reg_wdata = rx_byte;
    assign reg_we    = wr_commit;
    assign reg_re    = rd_capture;

    always_ff @(posedge clk) begin
        if (!rst_n) begin
            bit_cnt  <= '0;
            rx_shift <= '0;
            cmd_q    <= '0;
            rd_shift <= '0;
            miso_q   <= 1'b0;
        end else if (cs_n_sync) begin
            bit_cnt  <= '0;
            rx_shift <= '0;
            cmd_q    <= '0;
            rd_shift <= '0;
            miso_q   <= 1'b0;
        end else if (sclk_rise) begin
            if (bit_cnt != FRAME_RISING_EDGES) begin
                rx_shift <= {rx_shift[5:0], mosi_sync};
                bit_cnt  <= bit_cnt + 5'd1;
            end
            if (bit_cnt == 5'd7) begin
                cmd_q    <= rx_byte;
                rd_shift <= rx_byte[7] ? 8'h00 : reg_rdata;
            end
        end else if (sclk_fall && bit_cnt >= 5'd8 && bit_cnt <= 5'd15) begin
            miso_q   <= rd_shift[7];
            rd_shift <= {rd_shift[6:0], 1'b0};
        end
    end

    assign miso_o  = miso_q;
    assign miso_oe = ~cs_n_sync;

endmodule

`default_nettype wire

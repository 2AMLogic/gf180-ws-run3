// SPDX-License-Identifier: Apache-2.0
//
// sel_reg: select register for the device-characterization block.
//
// A serial-bus slave that turns the bus frames into the block's 13 parallel
// selection inputs: ADDR[9:0], MEAS_EN, RO_EN and RO_READ. The bus is SPI
// mode 0 (CPOL = 0, CPHA = 0), MSB first, with the antifuse controller's
// register-map encoding so one host driver serves both blocks:
//
//   frame        one CS_N_SEL-low frame of 16 SPI_SCLK pulses, MSB first:
//                command byte, then data byte
//   command byte {RW, REG_ADDR[6:0]}   RW = 1 host write, RW = 0 host read
//
//   | Addr  | Name | R/W | Reset | Contents                                  |
//   |-------|------|-----|-------|-------------------------------------------|
//   | 0x00  | SEL0 | R/W | 0x00  | ADDR[7:0]                                 |
//   | 0x01  | SEL1 | R/W | 0x00  | [4] = RO_READ                             |
//   |       |      |     |       | [3:0] = {RO_EN, MEAS_EN, ADDR[9:8]}       |
//   |       |      |     |       | [7:5] read 0, ignored on write            |
//
//   SEL0 write   loads a shadow byte only; the outputs do not move.
//   SEL1 write   copies the shadow and the new upper bits to the 13 outputs
//                in one CLK edge: the CLK edge that recognizes the 16th
//                SPI_SCLK rising edge of the frame.
//   Readback     returns the committed output value, not the shadow.
//   Unknown      a write is ignored, a read returns 0x00.
//   Aborted      CS_N_SEL rising before the 16th rising edge changes nothing,
//                neither the shadow nor the outputs. Rising edges beyond the
//                16th change nothing until CS_N_SEL rises.
//   MISO         driven (miso_oe = 1) from 1 to 2 CLK cycles after CS_N_SEL
//                falls until 1 to 2 CLK cycles after it rises, high-Z the rest
//                of the time; 0 during the command byte and for a whole write
//                frame, the read byte shifted out on SPI_SCLK falling edges.
//
// RO_READ is cryo-char's oscillator receiver-mode select (its complement
// read_b is made on die): 0, the reset default, isolates the receiver for the
// supply-current measurement and 1 passes the oscillator to the frequency
// readout. RO_EN is independent of it and starts the oscillator in either
// mode.
//
// Clocking: all logic runs in the CLK domain. SPI_SCLK, SPI_MOSI and CS_N_SEL
// are asynchronous inputs; each passes a two-flop synchronizer and SPI_SCLK
// edges are detected from the synchronized copy, so an edge is recognized
// 2 to 3 CLK cycles after it occurs at the pad. The host must keep:
//   - SPI_SCLK at most CLK / 8: at CLK = 25 MHz (CLOCK_PERIOD 40 ns) that is
//     3.125 MHz. MOSI is sampled up to 1 CLK cycle after a rising edge and
//     has to hold until the next falling edge; MISO is launched 2 to 3 CLK
//     cycles after a falling edge and has to be valid at the next rising
//     edge. A half period of 4 CLK cycles leaves at least 1 cycle of margin.
//   - CS_N_SEL low for at least 3 CLK cycles before the first SPI_SCLK edge
//     and for at least 3 CLK cycles after the 16th rising edge.
//   - CS_N_SEL high for at least 3 CLK cycles between frames.

`default_nettype none

module sel_reg (
    input  wire       clk,       // die clock, 25 MHz
    input  wire       rst_n,     // synchronous reset, active low

    input  wire       spi_sclk,  // SPI_SCLK, asynchronous, at most CLK / 8
    input  wire       spi_mosi,  // SPI_MOSI, asynchronous
    input  wire       spi_cs_n,  // CS_N_SEL, asynchronous, active low
    output wire       miso_o,    // SPI_MISO data
    output wire       miso_oe,   // SPI_MISO output enable, 0 = high-Z at the pad

    output wire [9:0] addr_o,    // ADDR[9:0], committed
    output wire       meas_en_o, // MEAS_EN, committed
    output wire       ro_en_o,   // RO_EN, committed
    output wire       ro_read_o  // RO_READ, committed
);

    localparam [4:0] FRAME_RISING_EDGES = 5'd16;

    // Bus synchronizers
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

    // Frame state
    logic [4:0]  bit_cnt;    // recognized SPI_SCLK rising edges of the current frame
    logic [6:0]  rx_shift;   // the last 7 MOSI bits, MSB first
    logic [7:0]  cmd_q;      // command byte, latched with its last bit
    logic [7:0]  rd_shift;   // read byte being shifted out, MSB first
    logic        miso_q;

    // Register state
    logic [7:0]  shadow_sel0;  // SEL0 shadow: ADDR[7:0] waiting for a SEL1 write
    logic [12:0] sel_q;        // committed outputs {RO_READ, RO_EN, MEAS_EN,
                               // ADDR[9:8], ADDR[7:0]}

    // The byte arriving on a rising edge: the command byte on the 8th, the data byte on the 16th
    wire [7:0] rx_byte = {rx_shift[6:0], mosi_sync};

    function automatic [7:0] read_data(input logic [6:0] addr);
        case (addr)
            7'h00:   read_data = sel_q[7:0];
            7'h01:   read_data = {3'b000, sel_q[12:8]};
            default: read_data = 8'h00;
        endcase
    endfunction

    always_ff @(posedge clk) begin
        if (!rst_n) begin
            bit_cnt     <= '0;
            rx_shift    <= '0;
            cmd_q       <= '0;
            rd_shift    <= '0;
            miso_q      <= 1'b0;
            shadow_sel0 <= '0;
            sel_q       <= '0;
        end else if (cs_n_sync) begin
            // CS_N_SEL high: no frame, and the edges of one are ignored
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
                // 8th rising edge: the command byte is complete
                cmd_q    <= rx_byte;
                rd_shift <= rx_byte[7] ? 8'h00 : read_data(rx_byte[6:0]);
            end
            if (bit_cnt == 5'd15 && cmd_q[7]) begin
                // 16th rising edge: a write frame is complete, commit it
                case (cmd_q[6:0])
                    7'h00:   shadow_sel0 <= rx_byte;
                    7'h01:   sel_q       <= {rx_byte[4:0], shadow_sel0};
                    default: ;
                endcase
            end
        end else if (sclk_fall && bit_cnt >= 5'd8 && bit_cnt <= 5'd15) begin
            // Falling edges after the 8th rising edge: launch the read byte
            miso_q   <= rd_shift[7];
            rd_shift <= {rd_shift[6:0], 1'b0};
        end
    end

    assign miso_o  = miso_q;
    assign miso_oe = ~cs_n_sync;

    assign {ro_read_o, ro_en_o, meas_en_o, addr_o} = sel_q;

endmodule

`default_nettype wire

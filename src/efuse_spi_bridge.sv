// SPDX-License-Identifier: Apache-2.0
//
// efuse_spi_bridge: Mode-0 (CPOL = 0, CPHA = 0) 16-bit SPI-to-parallel bridge
// for P4 `gf180-efuse-otp` (`variant-8x8`, 64-bit statistical array, `CS_N_EF`).
//
// Bridges the shared 16-bit `{RW, REG_ADDR[6:0], DATA[7:0]}` serial protocol
// onto `efuse_otp_ctrl`'s synchronous parallel ports (`rst` active-high,
// `addr[5:0]`, rising-edge `prog_en` and `rd_en`, `dout`, `busy`):
//
//   0x00 ADDR   (RW): [5:0] = target fuse bit address (row*8 + col, 0..63)
//   0x01 CMD    (WO): self-clearing 1-CLK request strobes (reads as 0x00):
//                       - 0x01 (bit 0 = RD_REQ): pulse `ctrl_rd_en` for 1 CLK
//                       - 0xA2 (DATA[7:4] == 4'hA, bit 1 = PROG_REQ, bit 0 == 0):
//                         pulse `ctrl_prog_en` for 1 CLK when `CTRL.ARM == 1`
//                         and `!ctrl_busy` (prevents accidental fuse blow)
//   0x02 CTRL   (RW): [0] = ARM (program-enable gate, reset 0),
//                     [1] = SOFT_RST (holds `ctrl_rst` high while set, reset 0)
//   0x03 STATUS (RO): {4'b0000, soft_rst, arm, ctrl_busy, ctrl_dout}
//   0x04 ID     (RO): 8'hE8 (eFuse 8x8 64-bit block signature)

`default_nettype none

module efuse_spi_bridge (
    input  wire       clk,          // 25 MHz die clock (or 10 MHz during program)
    input  wire       rst_n,        // synchronous active-low die reset

    input  wire       spi_sclk,     // SPI_SCLK, asynchronous, <= CLK / 8
    input  wire       spi_mosi,     // SPI_MOSI, asynchronous
    input  wire       spi_cs_n,     // CS_N_EF, asynchronous, active low
    output wire       miso_o,       // SPI_MISO data
    output wire       miso_oe,      // SPI_MISO output enable (1 while CS_N_EF low)

    output wire       ctrl_rst,     // active-high synchronous reset to efuse_otp_ctrl
    output wire [5:0] ctrl_addr,    // 6-bit fuse address (0..63) to efuse_otp_ctrl
    output wire       ctrl_prog_en, // 1-CLK rising-edge program request
    output wire       ctrl_rd_en,   // 1-CLK rising-edge read request
    input  wire       ctrl_dout,    // latched sense bit from efuse_otp_ctrl
    input  wire       ctrl_busy     // busy status from efuse_otp_ctrl
);

    localparam [6:0] REG_ADDR   = 7'h00;
    localparam [6:0] REG_CMD    = 7'h01;
    localparam [6:0] REG_CTRL   = 7'h02;
    localparam [6:0] REG_STATUS = 7'h03;
    localparam [6:0] REG_ID     = 7'h04;

    localparam [3:0] PROG_UNLOCK_KEY = 4'hA;
    localparam [7:0] EFUSE_ID_BYTE   = 8'hE8;

    wire reg_we;
    wire [6:0] reg_addr;
    wire [7:0] reg_wdata;
    logic [7:0] reg_rdata;

    spi_reg_bridge i_spi (
        .clk       (clk),
        .rst_n     (rst_n),
        .spi_sclk  (spi_sclk),
        .spi_mosi  (spi_mosi),
        .spi_cs_n  (spi_cs_n),
        .miso_o    (miso_o),
        .miso_oe   (miso_oe),
        .reg_addr  (reg_addr),
        .reg_wdata (reg_wdata),
        .reg_we    (reg_we),
        .reg_re    (),
        .reg_rdata (reg_rdata)
    );

    logic [5:0] addr_q;
    logic       arm_q;
    logic       soft_rst_q;
    logic       rd_pulse_q;
    logic       prog_pulse_q;

    wire cmd_write  = reg_we && (reg_addr == REG_CMD);
    wire rd_trig    = cmd_write && reg_wdata[0] && !ctrl_busy && !soft_rst_q;
    wire prog_trig  = cmd_write && !reg_wdata[0] && reg_wdata[1]
                      && (reg_wdata[7:4] == PROG_UNLOCK_KEY)
                      && arm_q && !ctrl_busy && !soft_rst_q;

    always_ff @(posedge clk) begin
        if (!rst_n) begin
            addr_q       <= 6'd0;
            arm_q        <= 1'b0;
            soft_rst_q   <= 1'b0;
            rd_pulse_q   <= 1'b0;
            prog_pulse_q <= 1'b0;
        end else begin
            // Command pulses auto-clear after one CLK cycle
            rd_pulse_q   <= rd_trig;
            prog_pulse_q <= prog_trig;

            if (reg_we) begin
                case (reg_addr)
                    REG_ADDR: addr_q <= reg_wdata[5:0];
                    REG_CTRL: begin
                        arm_q      <= reg_wdata[0];
                        soft_rst_q <= reg_wdata[1];
                    end
                    default: ;
                endcase
            end
        end
    end

    always_comb begin
        case (reg_addr)
            REG_ADDR:   reg_rdata = {2'b00, addr_q};
            REG_CMD:    reg_rdata = 8'h00;
            REG_CTRL:   reg_rdata = {6'b00_0000, soft_rst_q, arm_q};
            REG_STATUS: reg_rdata = {4'b0000, soft_rst_q, arm_q, ctrl_busy, ctrl_dout};
            REG_ID:     reg_rdata = EFUSE_ID_BYTE;
            default:    reg_rdata = 8'h00;
        endcase
    end

    assign ctrl_rst     = (~rst_n) | soft_rst_q;
    assign ctrl_addr    = addr_q;
    assign ctrl_rd_en   = rd_pulse_q;
    assign ctrl_prog_en = prog_pulse_q;

endmodule

`default_nettype wire

// SPDX-License-Identifier: Apache-2.0
//
// current_adc_aux_regs: Shared Run-3 `CS_N_AUX` (`spi_reg_bridge.sv`) byte-register
// peripheral wrapper around `current_adc_ctrl`, matching the exact 7-bit register
// bus convention of `gf180-ws-run3/src/{freq_counter,cbcm_drive}.sv` (mapped at
// `CS_N_AUX` `0x30..0x3F`, `aux_addr[6:4] == 3'b011`).
//
// Register map (`sub_addr[3:0]`):
//   | Offset | Name     | R/W | Reset | Bits                                               |
//   |--------|----------|-----|-------|----------------------------------------------------|
//   | 0x00   | CTRL     | R/W | 0x00  | [0] = START (self-clearing 1-CLK rising-edge kick) |
//   |        |          |     |       | [2:1] = RANGE[1:0] (00=R1, 01=R2, 10/11=R3 draft)  |
//   | 0x01   | STATUS   | RO  | 0x08  | {1'b0, comp_outb, comp_out, range_r2,              |
//   |        |          |     |       |  rst_sw, busy, ovf, done}                          |
//   | 0x02   | COUNT_LO | RO  | 0x00  | count[7:0]                                         |
//   | 0x03   | COUNT_HI | RO  | 0x00  | {ovf, count[14:8]}                                 |
//   | 0x04   | ID       | RO  | 0xC1  | 8'hC1 (`current_adc` peripheral signature)         |

`default_nettype none

module current_adc_aux_regs #(
    parameter int unsigned RESET_CYCLES = 16
) (
    input  wire        clk,
    input  wire        rst_n,

    // `spi_reg_bridge` (`CS_N_AUX`) 7-bit byte register port
    input  wire  [6:0] addr,
    input  wire  [7:0] wdata,
    input  wire        we,
    output wire [7:0] rdata,

    // Die-level shared frequency counter pulse output (DR-0004 s.2.2 -> `freq_counter.osc_in[k]`)
    output wire        f_out,
    output wire        busy,
    output wire        done,
    output wire        ovf,
    output wire [14:0] count,

    // Analog hard-macro (`current_adc_macro`) pins
    output wire        rst_sw,
    output wire        range_r2,
    output wire        comp_clk,
    input  wire        comp_out,
    input  wire        comp_outb
);

    logic [1:0] range_q;
    logic       start_pulse_q;

    // 2-FF synchronizers on asynchronous analog comparator status bits for `STATUS` readback
    (* ASYNC_REG = "TRUE" *) logic comp_out_meta_q, comp_out_sync_q;
    (* ASYNC_REG = "TRUE" *) logic comp_outb_meta_q, comp_outb_sync_q;

    wire _unused_addr_hi = |addr[6:4];

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            range_q          <= 2'b00;
            start_pulse_q    <= 1'b0;
            comp_out_meta_q  <= 1'b0;
            comp_out_sync_q  <= 1'b0;
            comp_outb_meta_q <= 1'b0;
            comp_outb_sync_q <= 1'b0;
        end else begin
            start_pulse_q    <= 1'b0;
            comp_out_meta_q  <= comp_out;
            comp_out_sync_q  <= comp_out_meta_q;
            comp_outb_meta_q <= comp_outb;
            comp_outb_sync_q <= comp_outb_meta_q;
            // DR-0005 s.1.2: writing CTRL with START=1 (wdata[0]) in any state restarts conversion;
            // writing CTRL with START=0 while busy has no effect.
            if (we && (addr[3:0] == 4'h0) && (!busy || wdata[0])) begin
                range_q       <= wdata[2:1];
                start_pulse_q <= wdata[0];
            end
        end
    end

    current_adc_ctrl #(
        .RESET_CYCLES (RESET_CYCLES)
    ) i_ctrl (
        .clk       (clk),
        .rst_n     (rst_n),
        .start     (start_pulse_q),
        .range     (range_q),
        .done      (done),
        .ovf       (ovf),
        .count     (count),
        .f_out     (f_out),
        .busy      (busy),
        .rst_sw    (rst_sw),
        .range_r2  (range_r2),
        .comp_clk  (comp_clk),
        .comp_out  (comp_out),
        .comp_outb (comp_outb)
    );

    function automatic [7:0] mux_rdata(
        input logic [3:0] low_addr,
        input logic [1:0] r_range,
        input logic [7:0] r_status,
        input logic [7:0] r_cnt_lo,
        input logic [7:0] r_cnt_hi
    );
        case (low_addr)
            4'h0:    mux_rdata = {5'b00000, r_range, 1'b0};
            4'h1:    mux_rdata = r_status;
            4'h2:    mux_rdata = r_cnt_lo;
            4'h3:    mux_rdata = r_cnt_hi;
            4'h4:    mux_rdata = 8'hC1;
            default: mux_rdata = 8'h00;
        endcase
    endfunction

    assign rdata = mux_rdata(
        addr[3:0],
        range_q,
        {1'b0, comp_outb_sync_q, comp_out_sync_q, range_r2, rst_sw, busy, ovf, done},
        count[7:0],
        {ovf, count[14:8]}
    );

endmodule

`default_nettype wire

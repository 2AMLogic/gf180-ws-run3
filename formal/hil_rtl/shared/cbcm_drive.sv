// SPDX-License-Identifier: Apache-2.0
//
// cbcm_drive: shared non-overlapping two-phase clock generator for CBCM.
//
// Drives the shared non-overlapping phases `phi1` and `phi2` for charge-based
// capacitance measurement (CBCM) structures across the die from the 25 MHz die
// clock `clk` (CLOCK_PERIOD 40 ns), controlled over a plain byte register port
// with the 7-bit register address convention of #7 (src/sel_reg.sv):
//
//   | Addr | Name | R/W | Reset | Contents                                     |
//   |------|------|-----|-------|----------------------------------------------|
//   | 0x00 | CTRL | R/W | 0x00  | [0] = EN (1 enables phi1/phi2; 0 drives both |
//   |      |      |     |       |   outputs low on the committing CLK edge)    |
//   |      |      |     |       | [7:1] read 0, ignored on write               |
//   | 0x01 | DIV0 | R/W | 0x02  | DIV[7:0]  half-period in CLK cycles          |
//   | 0x02 | DIV1 | R/W | 0x00  | DIV[15:8] half-period in CLK cycles          |
//   | 0x03 | DEAD | R/W | 0x01  | DEAD[7:0] non-overlap dead time in CLK       |
//   |      |      |     |       |   cycles between phi1 and phi2               |
//
//   Unknown addresses ignore writes and read back 0x00.
//
// Waveform and strict non-overlap guarantee:
//   - Effective dead time is clamped to at least one CLK cycle (40 ns at
//     25 MHz) so die-level routing skew cannot cause shoot-through:
//       eff_dead = (DEAD == 0) ? 1 : DEAD
//   - Effective half-period is clamped so each active phase is at least one
//     CLK cycle wide:
//       eff_div  = ({DIV1, DIV0} <= eff_dead) ? (eff_dead + 1) : {DIV1, DIV0}
//       eff_high = eff_div - eff_dead
//   - One full CBCM period consists of four states:
//       PHI1  (phi1 = 1, phi2 = 0) for `eff_high` CLK cycles
//       DEAD1 (phi1 = 0, phi2 = 0) for `eff_dead` CLK cycles
//       PHI2  (phi1 = 0, phi2 = 1) for `eff_high` CLK cycles
//       DEAD2 (phi1 = 0, phi2 = 0) for `eff_dead` CLK cycles
//     giving a symmetric full period of `2 * eff_div` CLK cycles
//     (`f_CBCM = f_CLK / (2 * eff_div)`, from 6.25 MHz at DIV = 2, DEAD = 1
//     down to 190.7 Hz at DIV = 65535). Sweeping DEAD while DIV > DEAD keeps
//     `f_CBCM` constant so shoot-through immunity can be checked directly.
//   - Writes to DIV0, DIV1 and DEAD update their configuration registers
//     immediately (and read back immediately), while the active waveform
//     reloads `{eff_high, eff_dead}` only on enable entry (`IDLE -> DEAD2`)
//     and at the end of a complete cycle (`DEAD2 -> PHI1`). Enabling always
//     starts with `eff_dead` both-low cycles (`DEAD2`), and `phi1` / `phi2`
//     are driven directly from dedicated flip-flops updated from mutually
//     exclusive next states, so `phi1 & phi2` is identically 0 across reset,
//     enable/disable edges, and arbitrary mid-run divider or dead-time writes.

`default_nettype none

module cbcm_drive (
    input  wire       clk,    // die clock, 25 MHz
    input  wire       rst_n,  // synchronous active-low reset

    input  wire [6:0] addr,   // 7-bit register address (#7 convention)
    input  wire [7:0] wdata,  // write data byte
    input  wire       we,     // write enable, synchronous to clk
    output wire [7:0] rdata,  // combinational readback byte

    output wire       phi1,   // phase-1 non-overlapping CBCM clock
    output wire       phi2    // phase-2 non-overlapping CBCM clock
);

    localparam [6:0] ADDR_CTRL = 7'h00;
    localparam [6:0] ADDR_DIV0 = 7'h01;
    localparam [6:0] ADDR_DIV1 = 7'h02;
    localparam [6:0] ADDR_DEAD = 7'h03;

    localparam [2:0] S_IDLE  = 3'd0;
    localparam [2:0] S_PHI1  = 3'd1;
    localparam [2:0] S_DEAD1 = 3'd2;
    localparam [2:0] S_PHI2  = 3'd3;
    localparam [2:0] S_DEAD2 = 3'd4;

    // Configuration registers
    logic        en_q;
    logic [15:0] div_q;
    logic [7:0]  dead_q;

    // Active-cycle latched timing and phase state
    logic [2:0]  state_q;
    logic [15:0] cnt_q;
    logic [15:0] act_high_q;
    logic [15:0] act_dead_q;
    logic        phi1_q;
    logic        phi2_q;

    // Next configuration values (so CTRL.EN and reload at a cycle boundary see
    // a write committing on the same CLK edge)
    wire        en_next   = (we && addr == ADDR_CTRL) ? wdata[0] : en_q;
    wire [7:0]  div0_next = (we && addr == ADDR_DIV0) ? wdata    : div_q[7:0];
    wire [7:0]  div1_next = (we && addr == ADDR_DIV1) ? wdata    : div_q[15:8];
    wire [7:0]  dead_next = (we && addr == ADDR_DEAD) ? wdata    : dead_q;

    wire [15:0] div_next    = {div1_next, div0_next};
    wire        dead_is_z   = (dead_next == 8'd0);
    wire [15:0] eff_dead    = dead_is_z ? 16'd1 : {8'd0, dead_next};
    wire [15:0] eff_dead_m1 = dead_is_z ? 16'd0 : {8'd0, dead_next - 8'd1};
    // Single-carry-chain equivalent of:
    //   eff_div     = (div_next <= eff_dead) ? (eff_dead + 16'd1) : div_next
    //   eff_high    = eff_div - eff_dead
    //   eff_high_m1 = eff_high - 16'd1
    wire [16:0] div_sub_m1  = {1'b0, div_next} + {1'b0, ~eff_dead};
    wire        div_gt_dead = div_sub_m1[16];
`ifndef PDK_gf180mcuD
    (* keep = 1 *) wire [15:0] eff_div = div_gt_dead ? div_next : (eff_dead + 16'd1);
`endif
    wire [15:0] raw_high    = div_next - eff_dead;
    wire [15:0] eff_high    = div_gt_dead ? raw_high         : 16'd1;
    wire [15:0] eff_high_m1 = div_gt_dead ? div_sub_m1[15:0] : 16'd0;

    logic [2:0]  state_next;
    logic [15:0] cnt_next;
    logic [15:0] act_high_next;
    logic [15:0] act_dead_next;

    always_comb begin
        state_next    = state_q;
        cnt_next      = cnt_q;
        act_high_next = act_high_q;
        act_dead_next = act_dead_q;

        if (!en_next) begin
            state_next = S_IDLE;
            cnt_next   = 16'd0;
        end else begin
            case (state_q)
                S_IDLE: begin
                    act_high_next = eff_high;
                    act_dead_next = eff_dead;
                    state_next    = S_DEAD2;
                    cnt_next      = eff_dead_m1;
                end

                S_PHI1: begin
                    if (cnt_q == 16'd0) begin
                        state_next = S_DEAD1;
                        cnt_next   = act_dead_q - 16'd1;
                    end else begin
                        cnt_next = cnt_q - 16'd1;
                    end
                end

                S_DEAD1: begin
                    if (cnt_q == 16'd0) begin
                        state_next = S_PHI2;
                        cnt_next   = act_high_q - 16'd1;
                    end else begin
                        cnt_next = cnt_q - 16'd1;
                    end
                end

                S_PHI2: begin
                    if (cnt_q == 16'd0) begin
                        state_next = S_DEAD2;
                        cnt_next   = act_dead_q - 16'd1;
                    end else begin
                        cnt_next = cnt_q - 16'd1;
                    end
                end

                S_DEAD2: begin
                    if (cnt_q == 16'd0) begin
                        act_high_next = eff_high;
                        act_dead_next = eff_dead;
                        state_next    = S_PHI1;
                        cnt_next      = eff_high_m1;
                    end else begin
                        cnt_next = cnt_q - 16'd1;
                    end
                end

                default: begin
                    state_next = S_IDLE;
                    cnt_next   = 16'd0;
                end
            endcase
        end
    end

    always_ff @(posedge clk) begin
        if (!rst_n) begin
            en_q       <= 1'b0;
            div_q      <= 16'h0002;
            dead_q     <= 8'h01;
            state_q    <= S_IDLE;
            cnt_q      <= 16'd0;
            act_high_q <= 16'd1;
            act_dead_q <= 16'd1;
            phi1_q     <= 1'b0;
            phi2_q     <= 1'b0;
        end else begin
            en_q       <= en_next;
            div_q      <= div_next;
            dead_q     <= dead_next;
            state_q    <= state_next;
            cnt_q      <= cnt_next;
            act_high_q <= act_high_next;
            act_dead_q <= act_dead_next;
            phi1_q     <= (state_next == S_PHI1);
            phi2_q     <= (state_next == S_PHI2);
        end
    end

    function automatic [7:0] read_data(
        input logic [6:0]  r_addr,
        input logic        r_en,
        input logic [15:0] r_div,
        input logic [7:0]  r_dead
    );
        case (r_addr)
            ADDR_CTRL: read_data = {7'd0, r_en};
            ADDR_DIV0: read_data = r_div[7:0];
            ADDR_DIV1: read_data = r_div[15:8];
            ADDR_DEAD: read_data = r_dead;
            default:   read_data = 8'h00;
        endcase
    endfunction

    assign rdata = read_data(addr, en_q, div_q, dead_q);
    assign phi1  = phi1_q;
    assign phi2  = phi2_q;

endmodule

`default_nettype wire

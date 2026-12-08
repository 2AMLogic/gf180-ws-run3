// SPDX-License-Identifier: Apache-2.0
//
// freq_counter: shared gated frequency counter for on-die oscillators.
//
// Counts rising edges of one selected asynchronous oscillator input over a
// programmable gate window measured in CLK cycles (25 MHz, CLOCK_PERIOD 40 ns),
// exposing a plain byte register port in the CLK domain with the 7-bit register
// address convention of #7 (src/sel_reg.sv):
//
//   | Addr | Name   | R/W | Reset | Contents                                   |
//   |------|--------|-----|-------|--------------------------------------------|
//   | 0x00 | CTRL   | R/W | 0x00  | [0] = START (write 1 when idle starts a    |
//   |      |        |     |       |   gate; self-clearing, reads 0; ignored    |
//   |      |        |     |       |   while BUSY = 1)                          |
//   |      |        |     |       | [7:1] read 0, ignored on write             |
//   | 0x01 | STATUS | R   | 0x00  | [0] = DONE (1 when gate finishes; cleared  |
//   |      |        |     |       |   on START; also driven on output `done`)  |
//   |      |        |     |       | [1] = BUSY (1 during settle + gate window) |
//   |      |        |     |       | [2] = OVF  (1 if 32-bit count saturated)   |
//   |      |        |     |       | [7:3] read 0; writes ignored               |
//   | 0x02 | IN_SEL | R/W | 0x00  | Selected input index (0 .. N_IN - 1;       |
//   |      |        |     |       |   writes >= N_IN or while BUSY ignored)    |
//   | 0x03 | GATE0  | R/W | 0x00  | GATE_LEN[7:0]   in CLK cycles              |
//   | 0x04 | GATE1  | R/W | 0x00  | GATE_LEN[15:8]  in CLK cycles              |
//   | 0x05 | GATE2  | R/W | 0x00  | GATE_LEN[23:16] in CLK cycles              |
//   | 0x06 | GATE3  | R/W | 0x00  | GATE_LEN[31:24] in CLK cycles              |
//   | 0x07 | COUNT0 | R   | 0x00  | COUNT[7:0]   latched completed edge count  |
//   | 0x08 | COUNT1 | R   | 0x00  | COUNT[15:8]  latched completed edge count  |
//   | 0x09 | COUNT2 | R   | 0x00  | COUNT[23:16] latched completed edge count  |
//   | 0x0A | COUNT3 | R   | 0x00  | COUNT[31:24] latched completed edge count  |
//
//   Unknown addresses ignore writes and read back 0x00. While BUSY = 1, writes
//   to CTRL, IN_SEL and GATE0..GATE3 are ignored, and COUNT0..COUNT3 continue
//   to return the previous completed measurement until the new gate finishes.
//   A START with GATE_LEN = 0 completes immediately with COUNT = 0, DONE = 1.
//   While idle (no gate running), oscillating inputs do not alter COUNT.
//
// Clock-domain crossing and maximum countable input frequency:
//   - Direct sampling of an asynchronous input in the 25 MHz CLK domain would
//     alias above ~12.5 MHz, whereas synchronizing a gate enable into the
//     oscillator domain would stall whenever the selected oscillator is stopped
//     (0 Hz) before or during a gate.
//   - Instead, each input `osc_in[i]` clocks its own 8-flop (16-state)
//     twisted-ring (Johnson) Gray counter (`j <= {j[6:0], ~j[7]}`): strictly
//     one bit changes per `osc_in[i]` rising edge, there is only a single
//     inverter of logic in the high-speed oscillator domain, and combinational
//     muxing stays off all oscillator clock nets. While a measurement runs,
//     `IN_SEL` is frozen and the selected 8-bit Johnson pointer passes through
//     a two-flop synchronizer (`j_meta` -> `j_sync`) in the CLK domain. After a
//     3-CLK prime window so `j_sync` reflects the frozen channel, the CLK
//     domain decodes the 4-bit modulo-16 phase, unwraps `delta = (bin_curr -
//     bin_prev) mod 16` on each of the `GATE_LEN` CLK edges, and accumulates
//     into a 32-bit saturating counter.
//   - Because only one bit of the Johnson vector flips per input rising edge,
//     metastability on `j_meta` resolves to either the pre-edge or post-edge
//     phase (+/-1 count across the gate, zero multi-bit corruption), and a
//     stopped or mid-gate-halted oscillator still finishes its gate on time.
//   - Maximum countable input frequency:
//     * Unwrapping limit: up to 14 edges per CLK cycle = 350 MHz at CLK = 25 MHz.
//     * Silicon STA limit (`gf180mcu_fd_sc_mcu7t5v0` multi-corner STA in
//       `librelane/freq_counter.sdc`): constrained and verified at **250 MHz**
//       (4.0 ns period) across corners, covering `cryo-char` ring oscillators
//       (13-81 MHz, plus cryogenic speedup) and `rf-char` prescaled ring,
//       substrate-aggressor and LC oscillator outputs.

`default_nettype none

module freq_counter #(
    parameter integer N_IN = 8
) (
    input  wire            clk,     // die clock, 25 MHz
    input  wire            rst_n,   // synchronous active-low reset

    input  wire [6:0]      addr,    // 7-bit register address (#7 convention)
    input  wire [7:0]      wdata,   // write data byte
    input  wire            we,      // write enable, synchronous to clk
    output wire [7:0]      rdata,   // combinational readback byte

    input  wire [N_IN-1:0] osc_in,  // asynchronous oscillator inputs
    output wire            done     // 1 when last measurement completed
);

    localparam [6:0] ADDR_CTRL   = 7'h00;
    localparam [6:0] ADDR_STATUS = 7'h01;
    localparam [6:0] ADDR_IN_SEL = 7'h02;
    localparam [6:0] ADDR_GATE0  = 7'h03;
    localparam [6:0] ADDR_GATE1  = 7'h04;
    localparam [6:0] ADDR_GATE2  = 7'h05;
    localparam [6:0] ADDR_GATE3  = 7'h06;
    localparam [6:0] ADDR_COUNT0 = 7'h07;
    localparam [6:0] ADDR_COUNT1 = 7'h08;
    localparam [6:0] ADDR_COUNT2 = 7'h09;
    localparam [6:0] ADDR_COUNT3 = 7'h0A;

    localparam [1:0] S_IDLE  = 2'd0;
    localparam [1:0] S_PRIME = 2'd1;
    localparam [1:0] S_COUNT = 2'd2;

    // Registered reset-clear flop in the CLK domain so `rst_n` is purely
    // synchronous across CLK flops while stopped (0 Hz) oscillator channels
    // still clear asynchronously to 0 during reset.
    logic osc_rst_n_q;
    always_ff @(posedge clk) begin
        if (!rst_n) begin
            osc_rst_n_q <= 1'b0;
        end else begin
            osc_rst_n_q <= 1'b1;
        end
    end

    // Per-input 8-flop (16-state) twisted-ring (Johnson) Gray counters in each
    // osc_in[gi] domain. Packed into one vector so Yosys elaborates plain flip-
    // flops with zero memory-lowering warnings.
    logic [8*N_IN-1:0] osc_johnson;

    genvar gi;
    generate
        for (gi = 0; gi < N_IN; gi = gi + 1) begin : gen_osc
            logic [7:0] osc_j_ch;

            always_ff @(posedge osc_in[gi] or negedge osc_rst_n_q) begin
                if (!osc_rst_n_q) begin
                    osc_j_ch <= 8'b0000_0000;
                end else begin
                    osc_j_ch <= {osc_j_ch[6:0], ~osc_j_ch[7]};
                end
            end

            assign osc_johnson[8*gi +: 8] = osc_j_ch;
        end
    endgenerate

    // Decode 8-bit Johnson state (0000_0000 .. 1111_1111 .. 1000_0000) to 4-bit
    // modulo-16 count in the 25 MHz CLK domain.
    function automatic [3:0] johnson8_to_bin(input logic [7:0] j);
        logic [2:0] low_cnt;
        begin
            low_cnt = {2'd0, j[0] ^ j[7]}
                    + {2'd0, j[1] ^ j[7]}
                    + {2'd0, j[2] ^ j[7]}
                    + {2'd0, j[3] ^ j[7]}
                    + {2'd0, j[4] ^ j[7]}
                    + {2'd0, j[5] ^ j[7]}
                    + {2'd0, j[6] ^ j[7]};
            johnson8_to_bin = {j[7], low_cnt};
        end
    endfunction

    // CLK-domain configuration and measurement state
    logic [7:0]  in_sel_q;
    logic [31:0] gate_len_q;

    logic [1:0]  state_q;
    logic [1:0]  prime_cnt_q;
    logic [31:0] gate_rem_q;
    logic [3:0]  bin_prev_q;
    logic [31:0] acc_q;
    logic        acc_ovf_q;

    logic [31:0] result_q;
    logic        done_q;
    logic        ovf_q;

    wire busy = (state_q != S_IDLE);

    // Select the active channel's 8-bit Johnson pointer (`in_sel_q` is frozen while busy)
    function automatic [7:0] mux_johnson(
        input logic [8*N_IN-1:0] all_j,
        input logic [7:0]        sel
    );
        integer idx;
        begin
            mux_johnson = 8'd0;
            for (idx = 0; idx < N_IN; idx = idx + 1) begin
                if ({24'd0, sel} == idx) begin
                    mux_johnson = all_j[8*idx +: 8];
                end
            end
        end
    endfunction

    wire [7:0] sel_j = mux_johnson(osc_johnson, in_sel_q);

    // Two-flop Gray/Johnson synchronizer into the 25 MHz CLK domain
    (* ASYNC_REG = "TRUE" *) logic [7:0] j_meta, j_sync;

    always_ff @(posedge clk) begin
        if (!rst_n) begin
            j_meta <= 8'd0;
            j_sync <= 8'd0;
        end else begin
            j_meta <= sel_j;
            j_sync <= j_meta;
        end
    end

    wire [3:0]  bin_curr  = johnson8_to_bin(j_sync);
    wire [3:0]  delta     = bin_curr - bin_prev_q;
    // Byte-parallel carry-lookahead equivalent of `{1'b0, acc_q} + {29'd0, delta}`:
    // upper 28 bits only increment by `c4`, so group propagate flags come directly
    // from `acc_q` registers without waiting for `j_sync -> johnson8_to_bin -> delta`.
    wire [4:0]  acc_lo5   = {1'b0, acc_q[3:0]} + {1'b0, delta};
    wire        c4        = acc_lo5[4];
    wire        all_11_4  = &acc_q[11:4];
    wire        all_19_12 = &acc_q[19:12];
    wire        all_27_20 = &acc_q[27:20];
    wire        all_31_28 = &acc_q[31:28];
    wire        c12       = c4  & all_11_4;
    wire        c20       = c12 & all_19_12;
    wire        c28       = c20 & all_27_20;
    wire        c32       = c28 & all_31_28;
    wire [7:0]  acc_b1    = acc_q[11:4]  + {7'd0, c4};
    wire [7:0]  acc_b2    = acc_q[19:12] + {7'd0, c12};
    wire [7:0]  acc_b3    = acc_q[27:20] + {7'd0, c20};
    wire [3:0]  acc_b4    = acc_q[31:28] + {3'd0, c28};
    wire [32:0] acc_sum   = {c32, acc_b4, acc_b3, acc_b2, acc_b1, acc_lo5[3:0]};
    wire        sum_ovf   = acc_ovf_q | c32;
    wire [31:0] sum_sat   = sum_ovf ? 32'hFFFF_FFFF : acc_sum[31:0];

    always_ff @(posedge clk) begin
        if (!rst_n) begin
            in_sel_q    <= 8'd0;
            gate_len_q  <= 32'd0;
            state_q     <= S_IDLE;
            prime_cnt_q <= 2'd0;
            gate_rem_q  <= 32'd0;
            bin_prev_q  <= 4'd0;
            acc_q       <= 32'd0;
            acc_ovf_q   <= 1'b0;
            result_q    <= 32'd0;
            done_q      <= 1'b0;
            ovf_q       <= 1'b0;
        end else begin
            case (state_q)
                S_IDLE: begin
                    if (we) begin
                        case (addr)
                            ADDR_CTRL: begin
                                if (wdata[0]) begin
                                    if (gate_len_q == 32'd0) begin
                                        result_q <= 32'd0;
                                        ovf_q    <= 1'b0;
                                        done_q   <= 1'b1;
                                    end else begin
                                        done_q      <= 1'b0;
                                        ovf_q       <= 1'b0;
                                        acc_q       <= 32'd0;
                                        acc_ovf_q   <= 1'b0;
                                        prime_cnt_q <= 2'd2;
                                        state_q     <= S_PRIME;
                                    end
                                end
                            end
                            ADDR_IN_SEL: begin
                                if ({24'd0, wdata} < N_IN) begin
                                    in_sel_q <= wdata;
                                end
                            end
                            ADDR_GATE0: gate_len_q[7:0]   <= wdata;
                            ADDR_GATE1: gate_len_q[15:8]  <= wdata;
                            ADDR_GATE2: gate_len_q[23:16] <= wdata;
                            ADDR_GATE3: gate_len_q[31:24] <= wdata;
                            default: ;
                        endcase
                    end
                end

                S_PRIME: begin
                    if (prime_cnt_q != 2'd0) begin
                        prime_cnt_q <= prime_cnt_q - 2'd1;
                    end else begin
                        bin_prev_q <= bin_curr;
                        acc_q      <= 32'd0;
                        acc_ovf_q  <= 1'b0;
                        gate_rem_q <= gate_len_q;
                        state_q    <= S_COUNT;
                    end
                end

                S_COUNT: begin
                    bin_prev_q <= bin_curr;
                    acc_q      <= sum_sat;
                    acc_ovf_q  <= sum_ovf;
                    if (gate_rem_q == 32'd1) begin
                        result_q   <= sum_sat;
                        ovf_q      <= sum_ovf;
                        done_q     <= 1'b1;
                        gate_rem_q <= 32'd0;
                        state_q    <= S_IDLE;
                    end else begin
                        gate_rem_q <= gate_rem_q - 32'd1;
                    end
                end

                default: begin
                    state_q <= S_IDLE;
                end
            endcase
        end
    end

    function automatic [7:0] read_data(
        input logic [6:0]  r_addr,
        input logic        r_ovf,
        input logic        r_busy,
        input logic        r_done,
        input logic [7:0]  r_in_sel,
        input logic [31:0] r_gate_len,
        input logic [31:0] r_result
    );
        case (r_addr)
            ADDR_CTRL:   read_data = 8'h00;
            ADDR_STATUS: read_data = {5'b00000, r_ovf, r_busy, r_done};
            ADDR_IN_SEL: read_data = r_in_sel;
            ADDR_GATE0:  read_data = r_gate_len[7:0];
            ADDR_GATE1:  read_data = r_gate_len[15:8];
            ADDR_GATE2:  read_data = r_gate_len[23:16];
            ADDR_GATE3:  read_data = r_gate_len[31:24];
            ADDR_COUNT0: read_data = r_result[7:0];
            ADDR_COUNT1: read_data = r_result[15:8];
            ADDR_COUNT2: read_data = r_result[23:16];
            ADDR_COUNT3: read_data = r_result[31:24];
            default:     read_data = 8'h00;
        endcase
    endfunction

    assign rdata = read_data(addr, ovf_q, busy, done_q, in_sel_q, gate_len_q, result_q);
    assign done  = done_q;

endmodule

`default_nettype wire

// SPDX-License-Identifier: Apache-2.0
//
// trng_nist_ctrl: NIST SP 800-90B full-entropy digital controller and iterative
// 2-block padded FIPS 180-4 SHA-256 vetted conditioner (`512 -> 128` bits =
// `4 x 32-bit` conditioned FIFO) for P5 `trng_entropy_macro`, mapped on the
// shared `CS_N_AUX` (`spi_reg_bridge.sv`) bus at `0x70..0x7F` (`aux_addr[6:4] == 3'b111`).
//
// Key architectural guarantees:
//   1. Programmable sample tick divider (`TRNG_DIV`, `0x72..0x73`, default `16'd249`
//      -> `100 kHz` at 25 MHz `clk`): generates glitch-free `sample_clk` rising half
//      a sample period ahead of the single-cycle `sample_en` strobe so the on-macro
//      2-FF synchronizer output `raw_bit` is settled >= 1 full `clk` cycle early.
//   2. Continuous NIST SP 800-90B s.4.4 health tests on `raw_bit`:
//      - Repetition Count Test (s.4.4.1): `C_RCT = 41` consecutive identical bits
//        ($1 + \lceil 20 / 0.5 \rceil$, $H_0 = 0.5, \alpha = 2^{-20}$).
//      - Adaptive Proportion Test (s.4.4.2): non-overlapping `W_APT = 512`-sample
//        windows counting total occurrences of window sample 0 ($x_0$, starting at
//        `count = 1` on sample 0) with exact Table 2 cutoff `C_APT = 411`
//        ($H_0 = 0.5, W = 512, \alpha \le 2^{-20}$).
//      - `N_STARTUP = 1024` consecutive clean raw samples required after reset or
//        `CLEAR_ERR` before `startup_pass` asserts and post-startup accumulation begins.
//      - Immediate 1-cycle fault flush: asserting `ht_fail_rct` or `ht_fail_apt`
//        flushes the 512-bit SHA-256 accumulator, aborts any in-flight SHA-256 round,
//        and flushes the `4 x 32-bit` conditioned FIFO in 1 `clk` cycle.
//   3. Exact 2-block padded FIPS 180-4 `SHA-256(512-bit message)` (`64 + 64 = 128`
//      cycles), truncating the 256-bit digest to its first 128 bits (`H0..H3`) per
//      NIST SP 800-90B s.3.1.5.1.2 (`h_in = 256 >= n_out + 64 = 192` -> full entropy)
//      and pushing 4 disjoint 32-bit words into the conditioned FIFO.
//   4. Atomic pop-on-read via `spi_reg_bridge.reg_re`: `0x74..0x77` (`TRNG_DATA0..3`)
//      expose little-endian bytes of `fifo[rd_ptr]` and pop `rd_ptr` on `reg_re` at
//      `0x77`; `0x78..0x7B` (`TRNG_RAW0..3`) expose the unconditional 32-bit raw
//      shift-collected word (`DR-0001`) and clear `raw_valid` on `reg_re` at `0x7B`.

`default_nettype none

// 32-bit 2x16-bit Carry-Select Adder (`O(16)` max carry chain + 1 mux2 stage):
// `(* keep *)` barrier nets on the parallel 16-bit upper sums prevent `abc` area-rewriting
// from re-serializing the adder into a 32-stage ripple chain at `ss_125C_4v50`.
module trng_add32_csel16 (
    input  wire [31:0] a,
    input  wire [31:0] b,
    output wire [31:0] sum
);
    (* keep = "true" *) wire [16:0] lo  = {1'b0, a[15:0]} + {1'b0, b[15:0]};
    (* keep = "true" *) wire [15:0] hi0 = a[31:16] + b[31:16];
    (* keep = "true" *) wire [15:0] hi1 = a[31:16] + b[31:16] + 16'd1;

    assign sum[15:0]  = lo[15:0];
    assign sum[31:16] = lo[16] ? hi1 : hi0;
endmodule

module trng_nist_ctrl (
    input  wire        clk,          // 25 MHz die clock
    input  wire        rst_n,        // synchronous active-low reset (`rst_n_sync`)

    // `CS_N_AUX` (`spi_reg_bridge.sv`) byte-register port (`0x70..0x7F`)
    input  wire  [6:0] addr,
    input  wire  [7:0] wdata,
    input  wire        we,           // 1-CLK write pulse (`aux_we & trng_sel`)
    input  wire        re,           // 1-CLK read pulse (`aux_re & trng_sel`)
    output logic [7:0] rdata,

    // `trng_entropy_macro` physical interface
    output wire        macro_rst_n,
    output wire        ring1_en,
    output wire        ring2_en,
    output wire        sample_clk,
    input  wire        raw_bit
);

    // NIST SP 800-90B s.4.4 & DR-0002 parameters (synced 1:1 with Lean 4 formal proof)
    localparam int unsigned C_RCT     = 41;
    localparam int unsigned W_APT     = 512;
    localparam int unsigned C_APT     = 411;
    localparam int unsigned N_STARTUP = 1024;

    // Register offsets within `0x70..0x7F` (`addr[3:0]`)
    localparam [3:0] REG_CTRL    = 4'h0; // 0x70 R/W (reset 8'h31)
    localparam [3:0] REG_STATUS  = 4'h1; // 0x71 RO
    localparam [3:0] REG_DIV_LO  = 4'h2; // 0x72 R/W (reset 8'hF9)
    localparam [3:0] REG_DIV_HI  = 4'h3; // 0x73 R/W (reset 8'h00)
    localparam [3:0] REG_DATA0   = 4'h4; // 0x74 RO
    localparam [3:0] REG_DATA1   = 4'h5; // 0x75 RO
    localparam [3:0] REG_DATA2   = 4'h6; // 0x76 RO
    localparam [3:0] REG_DATA3   = 4'h7; // 0x77 RO (pop conditioned 32-bit word on `re`)
    localparam [3:0] REG_RAW0    = 4'h8; // 0x78 RO
    localparam [3:0] REG_RAW1    = 4'h9; // 0x79 RO
    localparam [3:0] REG_RAW2    = 4'hA; // 0x7A RO
    localparam [3:0] REG_RAW3    = 4'hB; // 0x7B RO (clear `raw_valid` on `re`)
    localparam [3:0] REG_ID      = 4'hF; // 0x7F RO (8'h90)

    localparam [7:0] TRNG_ID_BYTE = 8'h90;

    // FIPS 180-4 s.5.3.3 SHA-256 initial hash words H^(0)
    localparam [31:0] SHA256_H0_INIT = 32'h6a09e667;
    localparam [31:0] SHA256_H1_INIT = 32'hbb67ae85;
    localparam [31:0] SHA256_H2_INIT = 32'h3c6ef372;
    localparam [31:0] SHA256_H3_INIT = 32'ha54ff53a;
    localparam [31:0] SHA256_H4_INIT = 32'h510e527f;
    localparam [31:0] SHA256_H5_INIT = 32'h9b05688c;
    localparam [31:0] SHA256_H6_INIT = 32'h1f83d9ab;
    localparam [31:0] SHA256_H7_INIT = 32'h5be0cd19;

    wire _unused_addr_hi = |addr[6:4];

    // FIPS 180-4 s.4.2.2 SHA-256 round constants K[0..63]
    function automatic [31:0] sha256_k(input logic [5:0] rnd);
        case (rnd)
            6'd00: sha256_k = 32'h428a2f98;  6'd01: sha256_k = 32'h71374491;
            6'd02: sha256_k = 32'hb5c0fbcf;  6'd03: sha256_k = 32'he9b5dba5;
            6'd04: sha256_k = 32'h3956c25b;  6'd05: sha256_k = 32'h59f111f1;
            6'd06: sha256_k = 32'h923f82a4;  6'd07: sha256_k = 32'hab1c5ed5;
            6'd08: sha256_k = 32'hd807aa98;  6'd09: sha256_k = 32'h12835b01;
            6'd10: sha256_k = 32'h243185be;  6'd11: sha256_k = 32'h550c7dc3;
            6'd12: sha256_k = 32'h72be5d74;  6'd13: sha256_k = 32'h80deb1fe;
            6'd14: sha256_k = 32'h9bdc06a7;  6'd15: sha256_k = 32'hc19bf174;
            6'd16: sha256_k = 32'he49b69c1;  6'd17: sha256_k = 32'hefbe4786;
            6'd18: sha256_k = 32'h0fc19dc6;  6'd19: sha256_k = 32'h240ca1cc;
            6'd20: sha256_k = 32'h2de92c6f;  6'd21: sha256_k = 32'h4a7484aa;
            6'd22: sha256_k = 32'h5cb0a9dc;  6'd23: sha256_k = 32'h76f988da;
            6'd24: sha256_k = 32'h983e5152;  6'd25: sha256_k = 32'ha831c66d;
            6'd26: sha256_k = 32'hb00327c8;  6'd27: sha256_k = 32'hbf597fc7;
            6'd28: sha256_k = 32'hc6e00bf3;  6'd29: sha256_k = 32'hd5a79147;
            6'd30: sha256_k = 32'h06ca6351;  6'd31: sha256_k = 32'h14292967;
            6'd32: sha256_k = 32'h27b70a85;  6'd33: sha256_k = 32'h2e1b2138;
            6'd34: sha256_k = 32'h4d2c6dfc;  6'd35: sha256_k = 32'h53380d13;
            6'd36: sha256_k = 32'h650a7354;  6'd37: sha256_k = 32'h766a0abb;
            6'd38: sha256_k = 32'h81c2c92e;  6'd39: sha256_k = 32'h92722c85;
            6'd40: sha256_k = 32'ha2bfe8a1;  6'd41: sha256_k = 32'ha81a664b;
            6'd42: sha256_k = 32'hc24b8b70;  6'd43: sha256_k = 32'hc76c51a3;
            6'd44: sha256_k = 32'hd192e819;  6'd45: sha256_k = 32'hd6990624;
            6'd46: sha256_k = 32'hf40e3585;  6'd47: sha256_k = 32'h106aa070;
            6'd48: sha256_k = 32'h19a4c116;  6'd49: sha256_k = 32'h1e376c08;
            6'd50: sha256_k = 32'h2748774c;  6'd51: sha256_k = 32'h34b0bcb5;
            6'd52: sha256_k = 32'h391c0cb3;  6'd53: sha256_k = 32'h4ed8aa4a;
            6'd54: sha256_k = 32'h5b9cca4f;  6'd55: sha256_k = 32'h682e6ff3;
            6'd56: sha256_k = 32'h748f82ee;  6'd57: sha256_k = 32'h78a5636f;
            6'd58: sha256_k = 32'h84c87814;  6'd59: sha256_k = 32'h8cc70208;
            6'd60: sha256_k = 32'h90befffa;  6'd61: sha256_k = 32'ha4506ceb;
            6'd62: sha256_k = 32'hbef9a3f7;  6'd63: sha256_k = 32'hc67178f2;
        endcase
    endfunction

    function automatic [31:0] sha_ch(input logic [31:0] x, input logic [31:0] y, input logic [31:0] z);
        sha_ch = (x & y) ^ (~x & z);
    endfunction

    function automatic [31:0] sha_maj(input logic [31:0] x, input logic [31:0] y, input logic [31:0] z);
        sha_maj = (x & y) ^ (x & z) ^ (y & z);
    endfunction

    function automatic [31:0] sha_big_sigma0(input logic [31:0] x);
        sha_big_sigma0 = {x[1:0], x[31:2]} ^ {x[12:0], x[31:13]} ^ {x[21:0], x[31:22]};
    endfunction

    function automatic [31:0] sha_big_sigma1(input logic [31:0] x);
        sha_big_sigma1 = {x[5:0], x[31:6]} ^ {x[10:0], x[31:11]} ^ {x[24:0], x[31:25]};
    endfunction

    function automatic [31:0] sha_small_sigma0(input logic [31:0] x);
        sha_small_sigma0 = {x[6:0], x[31:7]} ^ {x[17:0], x[31:18]} ^ {3'b000, x[31:3]};
    endfunction

    function automatic [31:0] sha_small_sigma1(input logic [31:0] x);
        sha_small_sigma1 = {x[16:0], x[31:17]} ^ {x[18:0], x[31:19]} ^ {10'd0, x[31:10]};
    endfunction

    // Control & divider registers
    logic        en_q;
    logic        out_mode_q;
    logic        ring1_en_q;
    logic        ring2_en_q;
    logic [7:0]  div_lo_q;
    logic [7:0]  div_hi_q;
    logic [15:0] div_cnt_q;
    logic        sample_clk_q;

    // Health-test & startup registers
    logic        rct_primed_q;
    logic        rct_last_q;
    logic [5:0]  rct_run_q;
    logic        ht_fail_rct_q;

    logic [8:0]  apt_idx_q;
    logic        apt_b0_q;
    logic [9:0]  apt_cnt_q;
    logic        ht_fail_apt_q;

    logic [9:0]  startup_cnt_q;
    logic        startup_pass_q;

    // Unconditional 32-bit raw tap registers (`DR-0001`)
    logic [31:0] raw_shift_q;
    logic [4:0]  raw_bit_cnt_q;
    logic [31:0] raw_word_q;
    logic        raw_valid_q;

    // SHA-256 2-block round engine (`2*64 + 8 + 2*64 + 4 = 268` cycles = 10.72 us @ 25 MHz):
    // `{w_q[0], ..., w_q[15]}` doubles as the 512-bit post-startup raw shift accumulator during
    // `SHA_IDLE`, eliminating a separate 511-bit `msg_acc_q` buffer and 512-bit load muxes.
    typedef enum logic [2:0] {
        SHA_IDLE     = 3'd0,
        SHA_BLK0     = 3'd1,
        SHA_BLK0_FIN = 3'd2,
        SHA_BLK1     = 3'd3,
        SHA_BLK1_FIN = 3'd4
    } sha_state_e;

    logic [8:0]   acc_cnt_q;
    sha_state_e   sha_state_q;
    logic [5:0]   sha_rnd_q;
    logic         sha_phase_q;
    logic [31:0]  w_q [0:15];
    logic [31:0]  sha_h_q [0:7];
    logic [31:0]  a_q, b_q, c_q, d_q, e_q, f_q, g_q, h_q;
    logic [31:0]  p_t1_q;
    logic [31:0]  p_wnext_q;

    // 4 x 32-bit conditioned output FIFO + sticky underflow flag
    logic [31:0] fifo_mem_q [0:3];
    logic [1:0]  fifo_rd_ptr_q;
    logic [1:0]  fifo_wr_ptr_q;
    logic [2:0]  fifo_count_q;
    logic        underflow_sticky_q;

    // Control write decodes
    wire ctrl_wr        = we && (addr[3:0] == REG_CTRL);
    wire div_lo_wr      = we && (addr[3:0] == REG_DIV_LO);
    wire div_hi_wr      = we && (addr[3:0] == REG_DIV_HI);
    wire clear_err_cmd  = ctrl_wr && wdata[2];
    wire mode_toggle    = ctrl_wr && (wdata[1] != out_mode_q);
    wire disable_cmd    = ctrl_wr && !wdata[0];

    wire [15:0] div_cfg = {div_hi_q, div_lo_q};
    wire [15:0] eff_div = (div_cfg == 16'd0) ? 16'd1 : div_cfg;

    wire [15:0] next_div_cfg = {
        div_hi_wr ? wdata : div_hi_q,
        div_lo_wr ? wdata : div_lo_q
    };
    wire [15:0] next_eff_div = (next_div_cfg == 16'd0) ? 16'd1 : next_div_cfg;

    wire sample_en = en_q && !clear_err_cmd && !disable_cmd && (div_cnt_q == 16'd0);

    // Combinational RCT / APT evaluation on incoming `raw_bit`
    logic [5:0] rct_run_next;
    logic       rct_trip_now;
    always_comb begin
        if (!rct_primed_q) begin
            rct_run_next = 6'd1;
            rct_trip_now = 1'b0;
        end else if (raw_bit == rct_last_q) begin
            rct_run_next = (rct_run_q < C_RCT[5:0]) ? (rct_run_q + 6'd1) : rct_run_q;
            rct_trip_now = (rct_run_next >= C_RCT[5:0]);
        end else begin
            rct_run_next = 6'd1;
            rct_trip_now = 1'b0;
        end
    end

    logic [9:0] apt_cnt_next;
    logic       apt_trip_now;
    always_comb begin
        if (apt_idx_q == 9'd0) begin
            apt_cnt_next = 10'd1;
            apt_trip_now = 1'b0;
        end else begin
            apt_cnt_next = (raw_bit == apt_b0_q) ? (apt_cnt_q + 10'd1) : apt_cnt_q;
            apt_trip_now = (apt_cnt_next >= C_APT[9:0]);
        end
    end

    wire fault_active = ht_fail_rct_q | ht_fail_apt_q
                      | (sample_en & (rct_trip_now | apt_trip_now));

    // Conditioned word availability & read/pop decode
    wire word_valid = (fifo_count_q != 3'd0) && !ht_fail_rct_q && !ht_fail_apt_q && startup_pass_q;
    wire data_reg_rd = re && (addr[3:2] == 2'b01); // 0x74..0x77
    wire cond_pop    = re && (addr[3:0] == REG_DATA3) && word_valid;
    wire raw_pop     = re && (addr[3:0] == REG_RAW3);

`ifdef FORMAL_SPINE_FAST_SHA
    // Top-level `chip_core_a1` spine formal checks abstract the 32-bit SHA-256 round
    // datapath (matching `formal/rtl_a4/trng_nist_ref.sv`) while keeping the entire
    // `trng_nist_ctrl` register map, health tests, startup gate, FIFO, and bus mux live.
    wire [31:0] h_rot_sum = raw_word_q ^ {26'h2a09e6, sha_rnd_q};
`else
    // 3:2 modulo-2^32 Carry-Save Adder helpers (1 full-adder gate delay per reduction stage)
    function automatic [31:0] csa_s(input logic [31:0] x, input logic [31:0] y, input logic [31:0] z);
        csa_s = x ^ y ^ z;
    endfunction

    function automatic [31:0] csa_c(input logic [31:0] x, input logic [31:0] y, input logic [31:0] z);
        csa_c = ((x & y) | (x & z) | (y & z)) << 1;
    endfunction

    // Phase-0 combinational signals: balanced CSA tree for `T1 = (h + K[t] + W[0]) + Sigma1(e) + Ch(e,f,g)`
    wire [31:0] sig1_e    = sha_big_sigma1(e_q);
    wire [31:0] ch_efg    = sha_ch(e_q, f_q, g_q);
    wire [31:0] k_rnd     = sha256_k(sha_rnd_q);

    // `t1_s1`/`t1_c1` reduces `(h_q, k_rnd, w_q[0])` in parallel with `Sigma1(e_q)` & `Ch(e,f,g)`
    wire [31:0] t1_s1     = csa_s(h_q, k_rnd, w_q[0]);
    wire [31:0] t1_c1     = csa_c(h_q, k_rnd, w_q[0]);
    wire [31:0] t1_s2     = csa_s(t1_s1, t1_c1, sig1_e);
    wire [31:0] t1_c2     = csa_c(t1_s1, t1_c1, sig1_e);
    wire [31:0] t1_s3     = csa_s(t1_s2, t1_c2, ch_efg);
    wire [31:0] t1_c3     = csa_c(t1_s2, t1_c2, ch_efg);
    wire [31:0] t1_sum;
    trng_add32_csel16 i_add_t1 (.a(t1_s3), .b(t1_c3), .sum(t1_sum));

    wire [31:0] ssig1_w14 = sha_small_sigma1(w_q[14]);
    wire [31:0] ssig0_w1  = sha_small_sigma0(w_q[1]);
    wire [31:0] w_s1      = csa_s(w_q[9], w_q[0], ssig0_w1);
    wire [31:0] w_c1      = csa_c(w_q[9], w_q[0], ssig0_w1);
    wire [31:0] w_s2      = csa_s(w_s1, w_c1, ssig1_w14);
    wire [31:0] w_c2      = csa_c(w_s1, w_c1, ssig1_w14);
    wire [31:0] w_next_15;
    trng_add32_csel16 i_add_wn (.a(w_s2), .b(w_c2), .sum(w_next_15));

    // Phase-1 combinational signals: `a_next = p_t1_q + Sigma0(a) + Maj(a,b,c)` & `e_next = d + p_t1_q`
    wire [31:0] sig0_a    = sha_big_sigma0(a_q);
    wire [31:0] maj_abc   = sha_maj(a_q, b_q, c_q);
    wire [31:0] a_s1      = csa_s(p_t1_q, sig0_a, maj_abc);
    wire [31:0] a_c1      = csa_c(p_t1_q, sig0_a, maj_abc);
    wire [31:0] a_next;
    wire [31:0] e_next;
    trng_add32_csel16 i_add_a (.a(a_s1), .b(a_c1), .sum(a_next));
    trng_add32_csel16 i_add_e (.a(d_q),  .b(p_t1_q), .sum(e_next));

    // Shared rotating final digest adder (`SHA_BLK0_FIN` 8 cycles, `SHA_BLK1_FIN` 4 cycles)
    wire [31:0] h_rot_sum;
    trng_add32_csel16 i_add_h (.a(sha_h_q[0]), .b(a_q), .sum(h_rot_sum));
`endif

    wire [2:0] count_after_pop = fifo_count_q - (cond_pop ? 3'd1 : 3'd0);
    wire       can_push_word   = (count_after_pop < 3'd4);

    integer i;

    always_ff @(posedge clk) begin
        if (!rst_n) begin
            en_q               <= 1'b1;
            out_mode_q         <= 1'b0;
            ring1_en_q         <= 1'b1;
            ring2_en_q         <= 1'b1;
            div_lo_q           <= 8'hF9;
            div_hi_q           <= 8'h00;
            div_cnt_q          <= 16'd249;
            sample_clk_q       <= 1'b0;

            rct_primed_q       <= 1'b0;
            rct_last_q         <= 1'b0;
            rct_run_q          <= 6'd0;
            ht_fail_rct_q      <= 1'b0;

            apt_idx_q          <= 9'd0;
            apt_b0_q           <= 1'b0;
            apt_cnt_q          <= 10'd0;
            ht_fail_apt_q      <= 1'b0;

            startup_cnt_q      <= 10'd0;
            startup_pass_q     <= 1'b0;

            raw_bit_cnt_q      <= 5'd0;
            raw_word_q         <= 32'd0;
            raw_valid_q        <= 1'b0;

            acc_cnt_q          <= 9'd0;
            sha_state_q        <= SHA_IDLE;
            sha_rnd_q          <= 6'd0;
            sha_phase_q        <= 1'b0;

            for (i = 0; i < 4; i = i + 1) begin
                fifo_mem_q[i]  <= 32'd0;
            end
            fifo_rd_ptr_q      <= 2'd0;
            fifo_wr_ptr_q      <= 2'd0;
            fifo_count_q       <= 3'd0;
            underflow_sticky_q <= 1'b0;
        end else begin
            // 1. Register writes (`TRNG_CTRL`, `TRNG_DIV_LO`, `TRNG_DIV_HI`)
            if (ctrl_wr) begin
                en_q       <= wdata[0];
                out_mode_q <= wdata[1];
                ring1_en_q <= wdata[4];
                ring2_en_q <= wdata[5];
            end
            if (div_lo_wr) begin
                div_lo_q <= wdata;
            end
            if (div_hi_wr) begin
                div_hi_q <= wdata;
            end

            // 2. Sample divider & glitch-free `sample_clk`
            if (clear_err_cmd || disable_cmd || !en_q || div_lo_wr || div_hi_wr) begin
                div_cnt_q    <= next_eff_div;
                sample_clk_q <= 1'b0;
            end else if (div_cnt_q == 16'd0) begin
                div_cnt_q    <= eff_div;
                sample_clk_q <= 1'b0;
            end else begin
                div_cnt_q <= div_cnt_q - 16'd1;
                if (div_cnt_q == ((eff_div >> 1) + 16'd1)) begin
                    sample_clk_q <= 1'b1;
                end
            end

            // 3. Unconditional 32-bit `RAW_DATA` tap (`DR-0001`: never gated by `ht_fail_*`)
            if (raw_pop) begin
                raw_valid_q <= 1'b0;
            end
            if (!en_q || disable_cmd || clear_err_cmd) begin
                raw_bit_cnt_q <= 5'd0;
            end else if (sample_en) begin
                if (raw_bit_cnt_q == 5'd31) begin
                    raw_word_q    <= {raw_shift_q[30:0], raw_bit};
                    raw_valid_q   <= 1'b1;
                    raw_bit_cnt_q <= 5'd0;
                end else begin
                    raw_bit_cnt_q <= raw_bit_cnt_q + 5'd1;
                end
            end

            // 4. Health tests (RCT s.4.4.1 & APT s.4.4.2) and 1,024-sample startup gate
            if (clear_err_cmd) begin
                rct_primed_q       <= 1'b0;
                rct_last_q         <= 1'b0;
                rct_run_q          <= 6'd0;
                ht_fail_rct_q      <= 1'b0;
                apt_idx_q          <= 9'd0;
                apt_b0_q           <= 1'b0;
                apt_cnt_q          <= 10'd0;
                ht_fail_apt_q      <= 1'b0;
                startup_cnt_q      <= 10'd0;
                startup_pass_q     <= 1'b0;
                underflow_sticky_q <= 1'b0;
            end else if (!en_q || disable_cmd) begin
                rct_primed_q   <= 1'b0;
                rct_run_q      <= 6'd0;
                apt_idx_q      <= 9'd0;
                apt_cnt_q      <= 10'd0;
                startup_cnt_q  <= 10'd0;
                startup_pass_q <= 1'b0;
            end else begin
                if (data_reg_rd && !word_valid) begin
                    underflow_sticky_q <= 1'b1;
                end

                if (sample_en) begin
                    // RCT update
                    rct_primed_q <= 1'b1;
                    rct_last_q   <= raw_bit;
                    rct_run_q    <= rct_run_next;
                    if (rct_trip_now) begin
                        ht_fail_rct_q <= 1'b1;
                    end

                    // APT update (`W_APT = 512`, `C_APT = 411`)
                    if (apt_idx_q == 9'd0) begin
                        apt_b0_q  <= raw_bit;
                        apt_cnt_q <= 10'd1;
                        apt_idx_q <= 9'd1;
                    end else begin
                        if (apt_trip_now) begin
                            ht_fail_apt_q <= 1'b1;
                        end
                        if (apt_idx_q == (W_APT[8:0] - 9'd1)) begin
                            apt_idx_q <= 9'd0;
                            apt_cnt_q <= 10'd0;
                        end else begin
                            apt_idx_q <= apt_idx_q + 9'd1;
                            apt_cnt_q <= apt_cnt_next;
                        end
                    end

                    // 1,024-sample startup gate (`0..1023`)
                    if (fault_active) begin
                        startup_cnt_q  <= 10'd0;
                        startup_pass_q <= 1'b0;
                    end else if (!startup_pass_q) begin
                        if (startup_cnt_q == (N_STARTUP[9:0] - 10'd1)) begin
                            startup_pass_q <= 1'b1;
                        end else begin
                            startup_cnt_q <= startup_cnt_q + 10'd1;
                        end
                    end
                end
            end

            // 5. SHA-256 vetted conditioner & 4 x 32-bit conditioned FIFO (1-cycle fault/mode/clear flush)
            if (clear_err_cmd || disable_cmd || !en_q || mode_toggle || out_mode_q || fault_active) begin
                acc_cnt_q     <= 9'd0;
                sha_state_q   <= SHA_IDLE;
                sha_rnd_q     <= 6'd0;
                sha_phase_q   <= 1'b0;
                fifo_rd_ptr_q <= 2'd0;
                fifo_wr_ptr_q <= 2'd0;
                fifo_count_q  <= 3'd0;
            end else begin
                // Pop conditioned word on `re` at `0x77` (`TRNG_DATA3`)
                if (cond_pop) begin
                    fifo_rd_ptr_q <= fifo_rd_ptr_q + 2'd1;
                end
                fifo_count_q <= count_after_pop;

                // 2-cycle pipelined SHA-256 2-block engine (`128 + 8 + 128 + 4 = 268` cycles = 10.72 us)
                case (sha_state_q)
                    SHA_IDLE: begin
                        // Accumulate 512 fresh post-startup bits directly into `{w_q[0..15]}`
                        if (sample_en && startup_pass_q && (fifo_count_q < 3'd4)) begin
                            if (acc_cnt_q == 9'd511) begin
                                acc_cnt_q   <= 9'd0;
                                sha_rnd_q   <= 6'd0;
                                sha_phase_q <= 1'b0;
                                sha_state_q <= SHA_BLK0;
                            end else begin
                                acc_cnt_q <= acc_cnt_q + 9'd1;
                            end
                        end
                    end

                    SHA_BLK0: begin
                        if (!sha_phase_q) begin
                            sha_phase_q <= 1'b1;
                        end else begin
                            sha_phase_q <= 1'b0;
                            if (sha_rnd_q == 6'd63) begin
                                sha_rnd_q   <= 6'd0;
                                sha_state_q <= SHA_BLK0_FIN;
                            end else begin
                                sha_rnd_q <= sha_rnd_q + 6'd1;
                            end
                        end
                    end

                    SHA_BLK0_FIN: begin
                        // 8 single-adder rotation cycles (`sha_rnd_q = 0..7`) commit H^(1)[0..7]
                        if (sha_rnd_q == 6'd7) begin
                            sha_rnd_q   <= 6'd0;
                            sha_phase_q <= 1'b0;
                            sha_state_q <= SHA_BLK1;
                        end else begin
                            sha_rnd_q <= sha_rnd_q + 6'd1;
                        end
                    end

                    SHA_BLK1: begin
                        if (!sha_phase_q) begin
                            sha_phase_q <= 1'b1;
                        end else begin
                            sha_phase_q <= 1'b0;
                            if (sha_rnd_q == 6'd63) begin
                                sha_rnd_q   <= 6'd0;
                                sha_state_q <= SHA_BLK1_FIN;
                            end else begin
                                sha_rnd_q <= sha_rnd_q + 6'd1;
                            end
                        end
                    end

                    SHA_BLK1_FIN: begin
                        // 4 single-adder rotation cycles (`sha_rnd_q = 0..3`) push H^(2)[0..3] (128 bits)
                        if (can_push_word) begin
                            fifo_mem_q[fifo_wr_ptr_q] <= h_rot_sum;
                            fifo_wr_ptr_q             <= fifo_wr_ptr_q + 2'd1;
                            fifo_count_q              <= count_after_pop + 3'd1;
                        end
                        if (sha_rnd_q == 6'd3) begin
                            sha_rnd_q   <= 6'd0;
                            sha_phase_q <= 1'b0;
                            sha_state_q <= SHA_IDLE;
                        end else begin
                            sha_rnd_q <= sha_rnd_q + 6'd1;
                        end
                    end

                    default: sha_state_q <= SHA_IDLE;
                endcase
            end
        end
    end

    // Datapath working registers (`raw_shift_q`, `w_q`, `sha_h_q`, `a_q..h_q`, `p_t1_q`, `p_wnext_q`):
    // `{w_q[0], ..., w_q[15]}` shifts incoming post-startup `raw_bit` directly during `SHA_IDLE`,
    // then shifts 32-bit schedule words during Phase 1 of `SHA_BLK0`/`SHA_BLK1`.
    wire dp_sample_tick = en_q && (div_cnt_q == 16'd0);
`ifndef FORMAL_SPINE_FAST_SHA
    integer j;
`endif

    always_ff @(posedge clk) begin
        if (dp_sample_tick) begin
            raw_shift_q <= {raw_shift_q[30:0], raw_bit};
        end

`ifndef FORMAL_SPINE_FAST_SHA
        case (sha_state_q)
            SHA_BLK0,
            SHA_BLK1: begin
                if (!sha_phase_q) begin
                    p_t1_q    <= t1_sum;
                    p_wnext_q <= w_next_15;
                end else begin
                    a_q <= a_next;
                    b_q <= a_q;
                    c_q <= b_q;
                    d_q <= c_q;
                    e_q <= e_next;
                    f_q <= e_q;
                    g_q <= f_q;
                    h_q <= g_q;
                    for (j = 0; j < 15; j = j + 1) begin
                        w_q[j] <= w_q[j + 1];
                    end
                    w_q[15] <= p_wnext_q;
                end
            end

            SHA_BLK0_FIN: begin
                // Rotate 8-word hash & working state through the single `h_rot_sum` adder (`0..7`)
                for (j = 0; j < 7; j = j + 1) begin
                    sha_h_q[j] <= sha_h_q[j + 1];
                end
                sha_h_q[7] <= h_rot_sum;

                a_q <= b_q;
                b_q <= c_q;
                c_q <= d_q;
                d_q <= e_q;
                e_q <= f_q;
                f_q <= g_q;
                g_q <= h_q;
                h_q <= h_rot_sum;

                if (sha_rnd_q == 6'd7) begin
                    w_q[0] <= 32'h8000_0000;
                    for (j = 1; j < 15; j = j + 1) begin
                        w_q[j] <= 32'h0000_0000;
                    end
                    w_q[15] <= 32'h0000_0200; // L = 512 bits (big-endian 64-bit length)
                end
            end

            SHA_BLK1_FIN: begin
                // Rotate `sha_h_q[0]` and `a_q` across cycles `0..3` so `h_rot_sum` yields `H0..H3`
                for (j = 0; j < 7; j = j + 1) begin
                    sha_h_q[j] <= sha_h_q[j + 1];
                end
                a_q <= b_q;
                b_q <= c_q;
                c_q <= d_q;
            end

            default: begin
                // `SHA_IDLE`: shift 512 post-startup raw bits directly into `{w_q[0], ..., w_q[15]}`!
                if (dp_sample_tick && startup_pass_q && (fifo_count_q < 3'd4)) begin
                    for (j = 0; j < 15; j = j + 1) begin
                        w_q[j] <= {w_q[j][30:0], w_q[j + 1][31]};
                    end
                    w_q[15] <= {w_q[15][30:0], raw_bit};

                    if (acc_cnt_q == 9'd511) begin
                        sha_h_q[0] <= SHA256_H0_INIT;
                        sha_h_q[1] <= SHA256_H1_INIT;
                        sha_h_q[2] <= SHA256_H2_INIT;
                        sha_h_q[3] <= SHA256_H3_INIT;
                        sha_h_q[4] <= SHA256_H4_INIT;
                        sha_h_q[5] <= SHA256_H5_INIT;
                        sha_h_q[6] <= SHA256_H6_INIT;
                        sha_h_q[7] <= SHA256_H7_INIT;

                        a_q <= SHA256_H0_INIT;
                        b_q <= SHA256_H1_INIT;
                        c_q <= SHA256_H2_INIT;
                        d_q <= SHA256_H3_INIT;
                        e_q <= SHA256_H4_INIT;
                        f_q <= SHA256_H5_INIT;
                        g_q <= SHA256_H6_INIT;
                        h_q <= SHA256_H7_INIT;
                    end
                end
            end
        endcase
`endif
    end

    // Combinational readback mux (`0x70..0x7F`)
    wire [1:0]  fifo_cnt_sat = (fifo_count_q >= 3'd3) ? 2'd3 : fifo_count_q[1:0];
    wire [31:0] head_word    = word_valid ? fifo_mem_q[fifo_rd_ptr_q] : 32'd0;

    always_comb begin
        case (addr[3:0])
            REG_CTRL:   rdata = {2'b00, ring2_en_q, ring1_en_q, 1'b0, 1'b0, out_mode_q, en_q};
            REG_STATUS: rdata = {fifo_cnt_sat, underflow_sticky_q, ht_fail_apt_q, ht_fail_rct_q, startup_pass_q, raw_valid_q, word_valid};
            REG_DIV_LO: rdata = div_lo_q;
            REG_DIV_HI: rdata = div_hi_q;
            REG_DATA0:  rdata = head_word[7:0];
            REG_DATA1:  rdata = head_word[15:8];
            REG_DATA2:  rdata = head_word[23:16];
            REG_DATA3:  rdata = head_word[31:24];
            REG_RAW0:   rdata = raw_word_q[7:0];
            REG_RAW1:   rdata = raw_word_q[15:8];
            REG_RAW2:   rdata = raw_word_q[23:16];
            REG_RAW3:   rdata = raw_word_q[31:24];
            REG_ID:     rdata = TRNG_ID_BYTE;
            default:    rdata = 8'h00;
        endcase
    end

    assign macro_rst_n = rst_n & en_q;
    assign ring1_en    = en_q & ring1_en_q;
    assign ring2_en    = en_q & ring2_en_q;
    assign sample_clk  = sample_clk_q;

endmodule

`default_nettype wire

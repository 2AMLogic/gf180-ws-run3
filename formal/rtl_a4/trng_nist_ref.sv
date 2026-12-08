// SPDX-License-Identifier: Apache-2.0
//
// Release A.4 NIST SP 800-90B TRNG Digital Controller & Atomic Pop-on-Read SPI Bridge
// Formal Verification Reference RTL (`CS_N_AUX 0x70..0x7F`).
//
// Implements:
//   1. `spi_reg_bridge_re`: SPI mode-0 16-bit frame bridge (`src/spi_reg_bridge.sv`)
//      extended with a single-CLK `reg_re` read strobe on the 8th `SPI_SCLK` rising edge
//      (`RW == 0`), asserting on the exact `posedge clk` where `rd_shift <= reg_rdata`
//      latches the pre-pop readback byte.
//   2. `trng_nist_ctrl_ref`: NIST SP 800-90B continuous health tests (`C_RCT = 41`,
//      `W = 512, C_APT = 411` for `H_0 = 0.5, alpha <= 2^-20`), 1,024-sample startup
//      gate, taint-free immediate flush (`ht_fail_rct || ht_fail_apt || clear_err ||
//      out_mode_toggle`), 512-bit post-startup accumulator -> vetted 2-block SHA-256
//      128-bit (`4 x 32-bit`) conditioned FIFO, and disjoint-index atomic pop-on-read
//      across `CS_N_AUX 0x74..0x77`.
//   3. `trng_spi_pop_top`: End-to-end composition of `spi_reg_bridge_re` driving
//      `trng_nist_ctrl_ref` on `CS_N_AUX`.

`default_nettype none

module spi_reg_bridge_re (
    input  wire       clk,
    input  wire       rst_n,

    input  wire       spi_sclk,
    input  wire       spi_mosi,
    input  wire       spi_cs_n,
    output wire       miso_o,
    output wire       miso_oe,

    output wire [6:0] reg_addr,
    output wire [7:0] reg_wdata,
    output wire       reg_we,
    output wire       reg_re,
    input  wire [7:0] reg_rdata
);

    localparam [4:0] FRAME_RISING_EDGES = 5'd16;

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

    logic [4:0] bit_cnt;
    logic [6:0] rx_shift;
    logic [7:0] cmd_q;
    logic [7:0] rd_shift;
    logic       miso_q;

    wire [7:0] rx_byte   = {rx_shift[6:0], mosi_sync};
    wire       cmd_ready = !cs_n_sync && sclk_rise && (bit_cnt == 5'd7);
    wire       wr_commit = !cs_n_sync && sclk_rise && (bit_cnt == 5'd15) && cmd_q[7];

    assign reg_addr  = cmd_ready ? rx_byte[6:0] : cmd_q[6:0];
    assign reg_wdata = rx_byte;
    assign reg_we    = wr_commit;
    assign reg_re    = cmd_ready && !rx_byte[7];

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


module trng_nist_ctrl_ref #(
    parameter [5:0]  C_RCT           = 6'd41,
    parameter [9:0]  C_APT           = 10'd411,
    parameter [10:0] STARTUP_SAMPLES = 11'd1024
) (
    input  wire         clk,
    input  wire         rst_n,

    // Synchronized raw entropy source interface
    input  wire         raw_valid,
    input  wire         raw_bit,

    // Vetted 2-block FIPS 180-4 SHA-256 conditioner (`512 -> 128` bits) interface
    output wire         sha_start,
    output wire         sha_abort,
    input  wire         sha_done,
    input  wire [127:0] sha_digest,

    // `CS_N_AUX` register bus (`0x70..0x7F`)
    input  wire [6:0]   reg_addr,
    input  wire [7:0]   reg_wdata,
    input  wire         reg_we,
    input  wire         reg_re,
    output logic [7:0]  reg_rdata,

    // Status outputs
    output wire         word_valid_o,
    output wire         startup_done_o,
    output wire         ht_fail_rct_o,
    output wire         ht_fail_apt_o,
    output wire         underflow_sticky_o,
    output wire         formal_no_replay_ok_o
);

    localparam [7:0] TRNG_BLOCK_ID = 8'h90;

    // Control registers (`0x70`)
    logic        en_q;
    logic        out_mode_q;

    // Diagnostic raw sample shift register (`0x72` — always live even when `ht_fail_*`)
    logic [7:0]  raw_shift_q;

    // NIST SP 800-90B §4.4.1 Repetition Count Test (`C_RCT = 41`)
    logic        rct_seeded_q;
    logic        rct_last_q;
    logic [5:0]  rct_run_q;
    logic        ht_fail_rct_q;

    // NIST SP 800-90B §4.4.2 Adaptive Proportion Test (`W = 512, C_APT = 411`)
    logic [8:0]  apt_win_pos_q;
    logic        apt_ref_q;
    logic [9:0]  apt_match_q;
    logic        ht_fail_apt_q;

    // 1,024-sample startup gate & 512-bit post-startup accumulator
    logic [10:0] startup_cnt_q;
    logic [9:0]  accum_cnt_q;
    logic        sha_busy_q;

    // `4 x 32-bit` conditioned FIFO (`0x74..0x77`)
    logic [31:0] fifo_w0_q, fifo_w1_q, fifo_w2_q, fifo_w3_q;
    logic [1:0]  rd_ptr_q;
    logic [2:0]  fifo_count_q;
    logic        underflow_sticky_q;

    // Formal provenance & global `(epoch, lane)` monotonic word-ID tracking registers
    (* keep = 1 *) logic [29:0] epoch_q;
    (* keep = 1 *) logic [31:0] fifo_id0_q, fifo_id1_q, fifo_id2_q, fifo_id3_q;
    (* keep = 1 *) logic        fifo_clean0_q, fifo_clean1_q, fifo_clean2_q, fifo_clean3_q;
    (* keep = 1 *) logic        ever_popped_q;
    (* keep = 1 *) logic [31:0] last_popped_id_q;
    (* keep = 1 *) logic        pop_replayed_sticky_q;
    (* keep = 1 *) logic        pop_tainted_sticky_q;

    // Address decode (`0x70..0x7F`)
    wire trng_sel     = (reg_addr[6:4] == 3'b111);
    wire ctrl_wr      = reg_we && (reg_addr == 7'h70);
    wire clear_err    = ctrl_wr && reg_wdata[2];
    wire en_next      = ctrl_wr ? reg_wdata[0] : en_q;
    wire mode_next    = ctrl_wr ? reg_wdata[1] : out_mode_q;
    wire mode_toggle  = ctrl_wr && (reg_wdata[1] != out_mode_q);

    // Combinational RCT & APT trip evaluation on incoming `raw_valid` sample
    wire [5:0] rct_run_cand = (!rct_seeded_q || (raw_bit != rct_last_q)) ? 6'd1 :
                              (rct_run_q == 6'h3F ? 6'h3F : (rct_run_q + 6'd1));
    wire       rct_trip_now = en_q && raw_valid && rct_seeded_q &&
                              (raw_bit == rct_last_q) && (rct_run_cand >= C_RCT);

    wire [9:0] apt_match_cand = (apt_win_pos_q == 9'd0) ? 10'd1 :
                                (apt_match_q + ((raw_bit == apt_ref_q) ? 10'd1 : 10'd0));
    wire       apt_trip_now   = en_q && raw_valid && (apt_win_pos_q != 9'd0) &&
                                (apt_match_cand >= C_APT);

    wire rct_fail_next = clear_err ? 1'b0 : (ht_fail_rct_q || rct_trip_now);
    wire apt_fail_next = clear_err ? 1'b0 : (ht_fail_apt_q || apt_trip_now);

    // Taint-free immediate flush trigger
    wire flush_now = !en_next || clear_err || mode_toggle || rct_fail_next || apt_fail_next;

    // Active front word selection & combinational readback mux
    wire startup_done = (startup_cnt_q == STARTUP_SAMPLES);
    wire word_valid   = en_q && !ht_fail_rct_q && !ht_fail_apt_q && (fifo_count_q != 3'd0);

    logic [31:0] active_word;
    logic [31:0] active_word_id;
    logic        active_word_clean;

    always_comb begin
        case (rd_ptr_q)
            2'd0: begin
                active_word       = fifo_w0_q;
                active_word_id    = fifo_id0_q;
                active_word_clean = fifo_clean0_q;
            end
            2'd1: begin
                active_word       = fifo_w1_q;
                active_word_id    = fifo_id1_q;
                active_word_clean = fifo_clean1_q;
            end
            2'd2: begin
                active_word       = fifo_w2_q;
                active_word_id    = fifo_id2_q;
                active_word_clean = fifo_clean2_q;
            end
            default: begin
                active_word       = fifo_w3_q;
                active_word_id    = fifo_id3_q;
                active_word_clean = fifo_clean3_q;
            end
        endcase
    end

    always_comb begin
        reg_rdata = 8'h00;
        if (trng_sel) begin
            case (reg_addr[3:0])
                4'h0: reg_rdata = {6'b000000, out_mode_q, en_q};
                4'h1: reg_rdata = {2'b00, sha_busy_q, underflow_sticky_q,
                                   ht_fail_apt_q, ht_fail_rct_q, startup_done, word_valid};
                4'h2: reg_rdata = raw_shift_q;
                4'h3: reg_rdata = {5'b00000, fifo_count_q};
                4'h4: reg_rdata = word_valid ? active_word[7:0]   : 8'h00;
                4'h5: reg_rdata = word_valid ? active_word[15:8]  : 8'h00;
                4'h6: reg_rdata = word_valid ? active_word[23:16] : 8'h00;
                4'h7: reg_rdata = word_valid ? active_word[31:24] : 8'h00;
                4'hF: reg_rdata = TRNG_BLOCK_ID;
                default: reg_rdata = 8'h00;
            endcase
        end
    end

    // Atomic pop-on-read & SHA-256 conditioner control strobes
    wire pop_req              = reg_re && (reg_addr == 7'h77);
    wire pop_valid            = !flush_now && pop_req && word_valid;
    wire pop_underflow        = !flush_now && pop_req && !word_valid;
    wire fifo_empty_after_pop = (fifo_count_q == 3'd0) || (pop_valid && (fifo_count_q == 3'd1));
    wire can_refill           = !flush_now && sha_busy_q && sha_done &&
                                fifo_empty_after_pop && (epoch_q != 30'h3FFF_FFFF);

    wire [9:0] accum_cand = (en_q && !flush_now && startup_done && raw_valid && (accum_cnt_q < 10'd512)) ?
                            (accum_cnt_q + 10'd1) : accum_cnt_q;
    wire       sha_busy_after_refill = can_refill ? 1'b0 : sha_busy_q;
    wire       launch_sha = !flush_now && startup_done && (accum_cand == 10'd512) &&
                            !sha_busy_after_refill;

    assign sha_start          = rst_n && launch_sha;
    assign sha_abort          = !rst_n || flush_now;
    assign word_valid_o          = word_valid;
    assign startup_done_o        = startup_done;
    assign ht_fail_rct_o         = ht_fail_rct_q;
    assign ht_fail_apt_o         = ht_fail_apt_q;
    assign underflow_sticky_o    = underflow_sticky_q;
    assign formal_no_replay_ok_o = !pop_replayed_sticky_q && !pop_tainted_sticky_q;

    always_ff @(posedge clk) begin
        if (!rst_n) begin
            en_q                  <= 1'b0;
            out_mode_q            <= 1'b0;
            raw_shift_q           <= 8'h00;
            rct_seeded_q          <= 1'b0;
            rct_last_q            <= 1'b0;
            rct_run_q             <= 6'd0;
            ht_fail_rct_q         <= 1'b0;
            apt_win_pos_q         <= 9'd0;
            apt_ref_q             <= 1'b0;
            apt_match_q           <= 10'd0;
            ht_fail_apt_q         <= 1'b0;
            startup_cnt_q         <= 11'd0;
            accum_cnt_q           <= 10'd0;
            sha_busy_q            <= 1'b0;
            fifo_w0_q             <= 32'h0;
            fifo_w1_q             <= 32'h0;
            fifo_w2_q             <= 32'h0;
            fifo_w3_q             <= 32'h0;
            rd_ptr_q              <= 2'd0;
            fifo_count_q          <= 3'd0;
            underflow_sticky_q    <= 1'b0;
            epoch_q               <= 30'd0;
            fifo_id0_q            <= 32'h0;
            fifo_id1_q            <= 32'h0;
            fifo_id2_q            <= 32'h0;
            fifo_id3_q            <= 32'h0;
            fifo_clean0_q         <= 1'b0;
            fifo_clean1_q         <= 1'b0;
            fifo_clean2_q         <= 1'b0;
            fifo_clean3_q         <= 1'b0;
            ever_popped_q         <= 1'b0;
            last_popped_id_q      <= 32'h0;
            pop_replayed_sticky_q <= 1'b0;
            pop_tainted_sticky_q  <= 1'b0;
        end else begin
            en_q       <= en_next;
            out_mode_q <= mode_next;

            // `RAW_DATA` shifts unconditionally on every `raw_valid` regardless of `ht_fail_*`!
            if (raw_valid) begin
                raw_shift_q <= {raw_shift_q[6:0], raw_bit};
            end

            // Sticky health-test flags & continuous RCT / APT state updates
            ht_fail_rct_q <= rct_fail_next;
            ht_fail_apt_q <= apt_fail_next;

            if (!en_next || clear_err) begin
                rct_seeded_q  <= 1'b0;
                rct_last_q    <= 1'b0;
                rct_run_q     <= 6'd0;
                apt_win_pos_q <= 9'd0;
                apt_ref_q     <= 1'b0;
                apt_match_q   <= 10'd0;
            end else if (en_q && raw_valid) begin
                rct_seeded_q  <= 1'b1;
                rct_last_q    <= raw_bit;
                rct_run_q     <= rct_run_cand;
                apt_win_pos_q <= apt_win_pos_q + 9'd1;
                if (apt_win_pos_q == 9'd0) begin
                    apt_ref_q <= raw_bit;
                end
                apt_match_q   <= apt_match_cand;
            end

            if (clear_err) begin
                underflow_sticky_q <= 1'b0;
            end else if (pop_underflow || (flush_now && pop_req && !clear_err)) begin
                underflow_sticky_q <= 1'b1;
            end

            if (flush_now) begin
                // Taint-free immediate flush: zeroes accumulator, aborts SHA-256, empties FIFO!
                if (!en_next || clear_err || mode_toggle) begin
                    startup_cnt_q <= 11'd0;
                end
                accum_cnt_q  <= 10'd0;
                sha_busy_q   <= 1'b0;
                rd_ptr_q     <= 2'd0;
                fifo_count_q <= 3'd0;
            end else begin
                // 1,024-sample startup gate
                if (startup_cnt_q < STARTUP_SAMPLES) begin
                    if (en_q && raw_valid) begin
                        startup_cnt_q <= startup_cnt_q + 11'd1;
                    end
                    accum_cnt_q  <= 10'd0;
                    sha_busy_q   <= 1'b0;
                    rd_ptr_q     <= 2'd0;
                    fifo_count_q <= 3'd0;
                end else begin
                    // Post-startup conditioned operation (`startup_cnt_q == 1024`)
                    if (pop_valid) begin
                        ever_popped_q    <= 1'b1;
                        last_popped_id_q <= active_word_id;
                        if (ever_popped_q && (active_word_id <= last_popped_id_q)) begin
                            pop_replayed_sticky_q <= 1'b1;
                        end
                        if (!active_word_clean) begin
                            pop_tainted_sticky_q <= 1'b1;
                        end
                    end

                    if (can_refill) begin
                        fifo_w0_q     <= sha_digest[31:0];
                        fifo_w1_q     <= sha_digest[63:32];
                        fifo_w2_q     <= sha_digest[95:64];
                        fifo_w3_q     <= sha_digest[127:96];
                        fifo_id0_q    <= {epoch_q, 2'd0};
                        fifo_id1_q    <= {epoch_q, 2'd1};
                        fifo_id2_q    <= {epoch_q, 2'd2};
                        fifo_id3_q    <= {epoch_q, 2'd3};
                        fifo_clean0_q <= 1'b1;
                        fifo_clean1_q <= 1'b1;
                        fifo_clean2_q <= 1'b1;
                        fifo_clean3_q <= 1'b1;
                        rd_ptr_q      <= 2'd0;
                        fifo_count_q  <= 3'd4;
                        epoch_q       <= epoch_q + 30'd1;
                    end else if (pop_valid) begin
                        if (fifo_count_q == 3'd1) begin
                            rd_ptr_q     <= 2'd0;
                            fifo_count_q <= 3'd0;
                        end else begin
                            rd_ptr_q     <= rd_ptr_q + 2'd1;
                            fifo_count_q <= fifo_count_q - 3'd1;
                        end
                    end

                    accum_cnt_q <= launch_sha ? 10'd0 : accum_cand;
                    sha_busy_q  <= launch_sha ? 1'b1  : sha_busy_after_refill;
                end
            end
        end
    end

endmodule


module trng_spi_pop_top (
    input  wire         clk,
    input  wire         rst_n,

    input  wire         spi_sclk,
    input  wire         spi_mosi,
    input  wire         spi_cs_n,
    output wire         miso_o,
    output wire         miso_oe,

    input  wire         raw_valid,
    input  wire         raw_bit,

    output wire         sha_start,
    output wire         sha_abort,
    input  wire         sha_done,
    input  wire [127:0] sha_digest,

    output wire         word_valid_o,
    output wire         startup_done_o,
    output wire         ht_fail_rct_o,
    output wire         ht_fail_apt_o,
    output wire         underflow_sticky_o,
    output wire         formal_no_replay_ok_o
);

    wire [6:0] aux_addr;
    wire [7:0] aux_wdata;
    wire       aux_we;
    wire       aux_re;
    wire [7:0] aux_rdata;

    spi_reg_bridge_re u_bridge (
        .clk       (clk),
        .rst_n     (rst_n),
        .spi_sclk  (spi_sclk),
        .spi_mosi  (spi_mosi),
        .spi_cs_n  (spi_cs_n),
        .miso_o    (miso_o),
        .miso_oe   (miso_oe),
        .reg_addr  (aux_addr),
        .reg_wdata (aux_wdata),
        .reg_we    (aux_we),
        .reg_re    (aux_re),
        .reg_rdata (aux_rdata)
    );

    trng_nist_ctrl_ref u_trng (
        .clk                (clk),
        .rst_n              (rst_n),
        .raw_valid          (raw_valid),
        .raw_bit            (raw_bit),
        .sha_start          (sha_start),
        .sha_abort          (sha_abort),
        .sha_done           (sha_done),
        .sha_digest         (sha_digest),
        .reg_addr           (aux_addr),
        .reg_wdata          (aux_wdata),
        .reg_we             (aux_we),
        .reg_re             (aux_re),
        .reg_rdata          (aux_rdata),
        .word_valid_o          (word_valid_o),
        .startup_done_o        (startup_done_o),
        .ht_fail_rct_o         (ht_fail_rct_o),
        .ht_fail_apt_o         (ht_fail_apt_o),
        .underflow_sticky_o    (underflow_sticky_o),
        .formal_no_replay_ok_o (formal_no_replay_ok_o)
    );

endmodule

`default_nettype wire

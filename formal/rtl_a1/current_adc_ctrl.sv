// SPDX-License-Identifier: Apache-2.0
//
// current_adc_ctrl: Synchronous digital controller & 15-bit saturating counter
// for `current_adc_macro` (spec/target-spec.md s.4, DR-0002 s.4, DR-0003 s.5,
// DR-0004 s.2.2).
//
// Key ratified & die-interface invariants:
//   - `start` is rising-edge triggered; `range[1:0]` is sampled on that edge:
//       * `2'b00` (R1, RATIFIED 100 pA..10 nA): `range_r2 = 0` (0.7706 pF),
//         count clock = `clk / 10` (2 MHz @ 20 MHz `clk`).
//       * `2'b01` (R2, RATIFIED 10 nA..1 uA):   `range_r2 = 1` (7.7058 pF),
//         count clock = `clk / 1`  (20 MHz @ 20 MHz `clk`).
//       * `2'b10`, `2'b11` (R3 reserved/DRAFT, `11` treated as `10`):
//         selects `range_r2 = 1`, count clock = `clk / 1`.
//   - `RESET` phase holds `rst_sw = 1` for `RESET_CYCLES` `clk` cycles so the
//     integrator settles to `vbias` before the first count (DR-0003 s.4), and
//     pulses `comp_clk` while `amp_out == vbias < v_trip` to clear
//     `comparator_dut`'s internal NOR SR output latch to `comp_out = 0` prior
//     to releasing `rst_sw`.
//   - `INTEGRATE` phase releases `rst_sw = 0`, strobes `comp_clk` and emits
//     one pulse per count clock on `f_out` (DR-0004 s.2.2) for the exact
//     duration of the conversion and no longer:
//       * In-range / non-overflow trip on count clock `N` (`1 .. 32767`):
//         emits `N` pulses on `f_out`, latches `count = N`, `ovf = 0`,
//         `done = 1`.
//       * Below-floor saturation on the `32,768`-th count clock: emits
//         `32,768` pulses on `f_out`, saturates `count = 15'd32767` (`2^15-1`),
//         asserts `ovf = 1` and `done = 1` (DR-0002 s.4, DR-0004 s.2.2).
//   - `done`, `ovf` and `count` hold valid until the next `start` rising edge.

`default_nettype none

module current_adc_ctrl #(
    parameter int unsigned RESET_CYCLES = 16  // >= 8 cycles recommended (>= 0.8 us @ 20 MHz)
) (
    input  wire        clk,
    input  wire        rst_n,

    // Block-level control & readout (spec/target-spec.md s.4 + DR-0004 s.2.2)
    input  wire        start,
    input  wire  [1:0] range,
    output logic       done,
    output logic       ovf,
    output logic [14:0] count,
    output wire        f_out,
    output wire        busy,

    // Analog hard-macro (`current_adc_macro`) interface
    output logic       rst_sw,
    output logic       range_r2,
    output wire        comp_clk,
    input  wire        comp_out,
    input  wire        comp_outb
);

    typedef enum logic [1:0] {
        ST_IDLE      = 2'd0,
        ST_RESET     = 2'd1,
        ST_INTEGRATE = 2'd2
    } state_t;

    state_t state;

    logic        start_d;
    wire         start_rise = start & ~start_d;

    logic [7:0]  rst_cnt;
    logic [3:0]  div_cnt;          // 0..9 divider for R1 (/10 count clock)
    logic        r1_pulse_q;       // registered 50%-duty 2 MHz pulse for R1
    logic        r2_active_q;      // registered enable for R2 (/1 count clock on ~clk)
    logic        rst_comp_clr_q;   // registered comparator SR-latch clear strobe during RESET

    assign busy = (state != ST_IDLE);

    // Glitch-free pulse generation:
    //   - On R1 (`range_r2 == 0`): `r1_pulse_q` is high for `div_cnt == 5..9`
    //     (5 `clk` cycles high, 5 `clk` cycles low) and sampled at `div_cnt == 9`.
    //   - On R2 (`range_r2 == 1`): `r2_active_q` updates strictly on `posedge clk`
    //     (while `~clk == 0`), so `(~clk) & r2_active_q` produces one clean
    //     half-cycle pulse per `clk` period during the LOW half-cycle of `clk`,
    //     giving the StrongARM comparator a full half-period to resolve into its
    //     NOR SR latch before the next `posedge clk` samples `comp_out`.
    wire r2_pulse = (~clk) & r2_active_q;

    assign f_out    = range_r2 ? r2_pulse : r1_pulse_q;
    assign comp_clk = rst_comp_clr_q | (range_r2 ? r2_pulse : r1_pulse_q);

    // Unused complementary comparator input tied off cleanly for lint
    wire _unused_comp_outb = comp_outb;

    always_ff @(posedge clk) begin
        if (!rst_n) begin
            state          <= ST_IDLE;
            start_d        <= 1'b0;
            done           <= 1'b0;
            ovf            <= 1'b0;
            count          <= 15'd0;
            rst_sw         <= 1'b1;
            range_r2       <= 1'b0;
            rst_cnt        <= 8'd0;
            div_cnt        <= 4'd0;
            r1_pulse_q     <= 1'b0;
            r2_active_q    <= 1'b0;
            rst_comp_clr_q <= 1'b0;
        end else begin
            start_d <= start;

            case (state)
                ST_IDLE: begin
                    rst_sw         <= 1'b1;
                    r1_pulse_q     <= 1'b0;
                    r2_active_q    <= 1'b0;
                    rst_comp_clr_q <= 1'b0;
                    if (start_rise) begin
                        // `11` treated as `10` per target-spec.md s.4; R2 & R3 use range_r2=1
                        range_r2 <= (range != 2'b00);
                        done     <= 1'b0;
                        ovf      <= 1'b0;
                        count    <= 15'd0;
                        rst_cnt  <= 8'(RESET_CYCLES);
                        div_cnt  <= 4'd0;
                        state    <= ST_RESET;
                    end
                end

                ST_RESET: begin
                    rst_sw      <= 1'b1;
                    r1_pulse_q  <= 1'b0;
                    r2_active_q <= 1'b0;
                    // Pulse `comp_clk` near the end of RESET (rst_cnt == 5..3) once
                    // `amp_out` has discharged to `vbias < v_trip`, then precharge
                    // (`comp_clk = 0`) on rst_cnt == 2..1 before releasing `rst_sw`.
                    rst_comp_clr_q <= (rst_cnt >= 8'd3) && (rst_cnt <= 8'd5);

                    if (rst_cnt <= 8'd1) begin
                        rst_cnt        <= 8'd0;
                        rst_comp_clr_q <= 1'b0;
                        rst_sw         <= 1'b0;
                        div_cnt        <= 4'd0;
                        r1_pulse_q     <= 1'b0;
                        r2_active_q    <= range_r2;
                        state          <= ST_INTEGRATE;
                    end else begin
                        rst_cnt <= rst_cnt - 8'd1;
                    end
                end

                ST_INTEGRATE: begin
                    rst_comp_clr_q <= 1'b0;

                    if (range_r2) begin
                        // /1 count clock: one `r2_pulse` just completed during `clk == 0`
                        if (count == 15'd32767) begin
                            // 32,768-th count clock reached without an earlier trip:
                            // saturate at 32,767 and assert `ovf` (32,768 pulses emitted)
                            count       <= 15'd32767;
                            ovf         <= 1'b1;
                            done        <= 1'b1;
                            r2_active_q <= 1'b0;
                            rst_sw      <= 1'b1;
                            state       <= ST_IDLE;
                        end else if (comp_out) begin
                            count       <= count + 15'd1;
                            ovf         <= 1'b0;
                            done        <= 1'b1;
                            r2_active_q <= 1'b0;
                            rst_sw      <= 1'b1;
                            state       <= ST_IDLE;
                        end else begin
                            count <= count + 15'd1;
                        end
                    end else begin
                        // /10 count clock (R1): div_cnt 0..4 low, 5..9 high (`r1_pulse_q`)
                        if (div_cnt == 4'd4) begin
                            div_cnt    <= 4'd5;
                            r1_pulse_q <= 1'b1;
                        end else if (div_cnt == 4'd9) begin
                            div_cnt    <= 4'd0;
                            r1_pulse_q <= 1'b0;
                            if (count == 15'd32767) begin
                                count  <= 15'd32767;
                                ovf    <= 1'b1;
                                done   <= 1'b1;
                                rst_sw <= 1'b1;
                                state  <= ST_IDLE;
                            end else if (comp_out) begin
                                count  <= count + 15'd1;
                                ovf    <= 1'b0;
                                done   <= 1'b1;
                                rst_sw <= 1'b1;
                                state  <= ST_IDLE;
                            end else begin
                                count <= count + 15'd1;
                            end
                        end else begin
                            div_cnt <= div_cnt + 4'd1;
                        end
                    end
                end

                default: begin
                    state          <= ST_IDLE;
                    rst_sw         <= 1'b1;
                    r1_pulse_q     <= 1'b0;
                    r2_active_q    <= 1'b0;
                    rst_comp_clr_q <= 1'b0;
                end
            endcase
        end
    end

endmodule

`default_nettype wire

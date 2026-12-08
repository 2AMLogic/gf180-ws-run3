// SPDX-License-Identifier: Apache-2.0
//
// Release B.0 (Slot B) Formal Verification RTL Models (`formal/rtl_b0/slot_b_models.sv`):
//   1. `yield_mismatch_ctrl_b0`: Exact standard-cell digital controller & predecoder
//      from `yield_mismatch_char_block` (`1,024`-address 1-CLK break-before-make across
//      134 Kelvin DUT switches + 8 ring-oscillator enables `480..487`, async `RST_N`
//      and mid-cycle `MEAS_EN=0` switch clear, and gate-vs-behavioral cal comparison).
//   2. `efuse_spi_bridge_b0` + `efuse_otp_ctrl_b0` -> `efuse_256_b0_top`: Exact `AW = 8`
//      (`ROWS = 32, COLS = 8`, `256`-bit, `ID = 8'hEB`) Slot B eFuse SPI bridge and
//      synchronous OTP controller.
//   3. `pdn_cp_ctrl_b0`: Exact Slot B `PDN_STEP_CTRL` (`CS_N_AUX 0x50..0x52`),
//      `CP_LOAD_CTRL` (`CS_N_AUX 0x40..0x42`), `0x23 == 8'hB0` Slot B signature, and
//      16-bit maximal-length Galois LFSR (`x^16 + x^14 + x^13 + x^11 + 1`) PRBS engine.

`default_nettype none

// -----------------------------------------------------------------------------
// 1. Slot B `yield_mismatch_char_block` Digital Controller & Predecoder
// -----------------------------------------------------------------------------
module yield_mismatch_ctrl_b0 (
    input  wire         CLK,
    input  wire         RST_N,
    input  wire [9:0]   ADDR,
    input  wire         MEAS_EN,
    input  wire         RO_EN,
    input  wire         RO_READ,
    input  wire         ro_div_msb,

    output wire         READY,
    output wire         RO_OUT,
    output wire         kelv_en_o,
    output wire [9:0]   addr_q_o,
    output wire [133:0] dut_sw_gate_o,
    output wire [133:0] dut_sw_gate_fixed_o,
    output wire [133:0] dut_sw_behav_o,
    output wire [7:0]   ro_en_ch_o,
    output wire         valid_kelv_gate_o,
    output wire         valid_kelv_gate_fixed_o,
    output wire         valid_kelv_behav_o
);

    // 10-bit registered address (`dffrnq_1`: posedge CLK, async active-low RST_N)
    logic [9:0] addr_q;
    always_ff @(posedge CLK or negedge RST_N) begin
        if (!RST_N) begin
            addr_q <= 10'd0;
        end else begin
            addr_q <= ADDR;
        end
    end

    // Exact physical standard-cell predecoder (`build_ctrl_div_subcell` in `yield_mismatch_char_block`)
    wire [9:0] aqn    = ~addr_q;
    wire       hi89_0 = aqn[8] & aqn[9];
    wire       hi89_1 = addr_q[8] & aqn[9]; // Post-fix (`B.0-r4`) `ADDR[9:8] == 2'b01` gate for group 31

    wire [3:0] d01 = { addr_q[1] & addr_q[0],  addr_q[1] & aqn[0],
                       aqn[1]    & addr_q[0],  aqn[1]    & aqn[0] };
    wire [3:0] d23 = { addr_q[3] & addr_q[2],  addr_q[3] & aqn[2],
                       aqn[3]    & addr_q[2],  aqn[3]    & aqn[2] };
    wire [3:0] d45 = { addr_q[5] & addr_q[4],  addr_q[5] & aqn[4],
                       aqn[5]    & addr_q[4],  aqn[5]    & aqn[4] };
    wire [3:0] d67 = { addr_q[7] & addr_q[6],  addr_q[7] & aqn[6],
                       aqn[7]    & addr_q[6],  aqn[7]    & aqn[6] };
    wire [3:0] d679 = { d67[3] & hi89_0, d67[2] & hi89_0,
                        d67[1] & hi89_0, d67[0] & hi89_0 };

    wire [15:0] idx_sel;
    genvar gi;
    generate
        for (gi = 0; gi < 16; gi = gi + 1) begin : gen_idx
            assign idx_sel[gi] = d01[gi & 3] & d23[gi >> 2];
        end
    endgenerate

    // Populated Kelvin groups `KELV_GROUPS = (1, 2, 3, 4, 5, 6, 7, 8, 10, 31)`
    wire g_raw_1  = d45[1] & d679[0];
    wire g_raw_2  = d45[2] & d679[0];
    wire g_raw_3  = d45[3] & d679[0];
    wire g_raw_4  = d45[0] & d679[1];
    wire g_raw_5  = d45[1] & d679[1];
    wire g_raw_6  = d45[2] & d679[1];
    wire g_raw_7  = d45[3] & d679[1];
    wire g_raw_8  = d45[0] & d679[2];
    wire g_raw_10 = d45[2] & d679[2];
    wire g_raw_31 = d45[3] & d679[3]; // Pre-fix (`B.0-r3`): `(31 >> 2) & 3 == 3` with `hi89_0` (`ADDR = 240..255`)
    wire g_raw_31_fixed = d45[3] & (d67[3] & hi89_1); // Post-fix (`B.0-r4`): `hi89_1` (`ADDR = 496..511`)

    wire vk_g10 = g_raw_10 & d23[0];                     // `idx in 0..3` (`ADDR = 160..163`)
    wire vk_g31 = g_raw_31 & d23[3] & addr_q[1];         // Pre-fix (`B.0-r3`): `ADDR = 254..255`
    wire vk_g31_fixed = g_raw_31_fixed & d23[3] & addr_q[1]; // Post-fix (`B.0-r4`): `ADDR = 510..511`

    wire valid_kelv_gate = g_raw_1 | g_raw_2 | g_raw_3 | g_raw_4 |
                           g_raw_5 | g_raw_6 | g_raw_7 | g_raw_8 |
                           vk_g10  | vk_g31;

    wire valid_kelv_gate_fixed = g_raw_1 | g_raw_2 | g_raw_3 | g_raw_4 |
                                 g_raw_5 | g_raw_6 | g_raw_7 | g_raw_8 |
                                 vk_g10  | vk_g31_fixed;

    wire valid_kelv_behav = ((addr_q >= 10'd16) && (addr_q <= 10'd143)) ||
                            ((addr_q >= 10'd160) && (addr_q <= 10'd163)) ||
                            (addr_q == 10'd510) ||
                            (addr_q == 10'd511);

    // 1-CLK break-before-make enable flop (`kelv_rn = RST_N && MEAS_EN`)
    wire kelv_rn = RST_N && MEAS_EN;
    logic kelv_en_q;
    always_ff @(posedge CLK or negedge kelv_rn) begin
        if (!kelv_rn) begin
            kelv_en_q <= 1'b0;
        end else begin
            kelv_en_q <= (addr_q == ADDR) && valid_kelv_gate;
        end
    end

    wire grp_sel_1  = g_raw_1  & kelv_en_q;
    wire grp_sel_2  = g_raw_2  & kelv_en_q;
    wire grp_sel_3  = g_raw_3  & kelv_en_q;
    wire grp_sel_4  = g_raw_4  & kelv_en_q;
    wire grp_sel_5  = g_raw_5  & kelv_en_q;
    wire grp_sel_6  = g_raw_6  & kelv_en_q;
    wire grp_sel_7  = g_raw_7  & kelv_en_q;
    wire grp_sel_8  = g_raw_8  & kelv_en_q;
    wire grp_sel_10 = g_raw_10 & kelv_en_q;
    wire grp_sel_31 = g_raw_31 & kelv_en_q;
    wire grp_sel_31_fixed = g_raw_31_fixed & kelv_en_q;

    // All 134 physical Kelvin transmission-gate switch enables (`8 * 16 + 4 + 2 = 134`)
    assign dut_sw_gate_o = {
        {2{grp_sel_31}} & idx_sel[15:14],
        {4{grp_sel_10}} & idx_sel[3:0],
        {16{grp_sel_8}} & idx_sel,
        {16{grp_sel_7}} & idx_sel,
        {16{grp_sel_6}} & idx_sel,
        {16{grp_sel_5}} & idx_sel,
        {16{grp_sel_4}} & idx_sel,
        {16{grp_sel_3}} & idx_sel,
        {16{grp_sel_2}} & idx_sel,
        {16{grp_sel_1}} & idx_sel
    };

    assign dut_sw_gate_fixed_o = {
        {2{grp_sel_31_fixed}} & idx_sel[15:14],
        {4{grp_sel_10}} & idx_sel[3:0],
        {16{grp_sel_8}} & idx_sel,
        {16{grp_sel_7}} & idx_sel,
        {16{grp_sel_6}} & idx_sel,
        {16{grp_sel_5}} & idx_sel,
        {16{grp_sel_4}} & idx_sel,
        {16{grp_sel_3}} & idx_sel,
        {16{grp_sel_2}} & idx_sel,
        {16{grp_sel_1}} & idx_sel
    };

    genvar bi;
    generate
        for (bi = 0; bi < 128; bi = bi + 1) begin : gen_behav_16_143
            assign dut_sw_behav_o[bi] = kelv_en_q & (addr_q == (10'd16 + bi[9:0]));
        end
        for (bi = 0; bi < 4; bi = bi + 1) begin : gen_behav_160_163
            assign dut_sw_behav_o[128 + bi] = kelv_en_q & (addr_q == (10'd160 + bi[9:0]));
        end
    endgenerate
    assign dut_sw_behav_o[132] = kelv_en_q & (addr_q == 10'd510);
    assign dut_sw_behav_o[133] = kelv_en_q & (addr_q == 10'd511);

    // Combinational RO decode (`ADDR = 480..487`, `10'b01_1110_0xxx`)
    wire ro_addr_hit = (~ADDR[9]) & ADDR[8] & ADDR[7] & ADDR[6] & ADDR[5] &
                       (~ADDR[4]) & (~ADDR[3]) & RST_N;
    wire ro_ready    = ro_addr_hit & (RO_EN | RO_READ);
    wire ro_grp_en   = ro_addr_hit & RO_EN;

    genvar rc;
    generate
        for (rc = 0; rc < 8; rc = rc + 1) begin : gen_ro
            assign ro_en_ch_o[rc] = ro_grp_en & (ADDR[2:0] == rc[2:0]);
        end
    endgenerate

    assign READY              = kelv_en_q | ro_ready;
    assign RO_OUT             = (ro_grp_en & RO_READ) ? ro_div_msb : 1'b0;
    assign kelv_en_o          = kelv_en_q;
    assign addr_q_o           = addr_q;
    assign valid_kelv_gate_o       = valid_kelv_gate;
    assign valid_kelv_gate_fixed_o = valid_kelv_gate_fixed;
    assign valid_kelv_behav_o      = valid_kelv_behav;

endmodule


// -----------------------------------------------------------------------------
// 2. Slot B `AW = 8` (`256`-Bit `32 x 8`) `efuse_spi_bridge` + `efuse_otp_ctrl`
// -----------------------------------------------------------------------------
module efuse_spi_bridge_b0 (
    input  wire       clk,
    input  wire       rst_n,

    input  wire       spi_sclk,
    input  wire       spi_mosi,
    input  wire       spi_cs_n,
    output wire       miso_o,
    output wire       miso_oe,

    output wire       ctrl_rst,
    output wire [7:0] ctrl_addr,
    output wire       ctrl_prog_en,
    output wire       ctrl_rd_en,
    input  wire       ctrl_dout,
    input  wire       ctrl_busy
);

    localparam [6:0] REG_ADDR   = 7'h00;
    localparam [6:0] REG_CMD    = 7'h01;
    localparam [6:0] REG_CTRL   = 7'h02;
    localparam [6:0] REG_STATUS = 7'h03;
    localparam [6:0] REG_ID     = 7'h04;

    localparam [3:0] PROG_UNLOCK_KEY = 4'hA;
    localparam [7:0] EFUSE_ID_BYTE   = 8'hEB;

    wire       reg_we;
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
        .reg_rdata (reg_rdata)
    );

    logic [7:0] addr_q;
    logic       arm_q;
    logic       soft_rst_q;
    logic       rd_pulse_q;
    logic       prog_pulse_q;

    wire cmd_write = reg_we && (reg_addr == REG_CMD);
    wire rd_trig   = cmd_write && reg_wdata[0] && !ctrl_busy && !soft_rst_q;
    wire prog_trig = cmd_write && !reg_wdata[0] && reg_wdata[1]
                     && (reg_wdata[7:4] == PROG_UNLOCK_KEY)
                     && arm_q && !ctrl_busy && !soft_rst_q;

    always_ff @(posedge clk) begin
        if (!rst_n) begin
            addr_q       <= 8'd0;
            arm_q        <= 1'b0;
            soft_rst_q   <= 1'b0;
            rd_pulse_q   <= 1'b0;
            prog_pulse_q <= 1'b0;
        end else begin
            rd_pulse_q   <= rd_trig;
            prog_pulse_q <= prog_trig;

            if (reg_we) begin
                case (reg_addr)
                    REG_ADDR: addr_q <= reg_wdata;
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
            REG_ADDR:   reg_rdata = addr_q;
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


module efuse_otp_ctrl_b0 #(
    parameter integer PULSE_N  = 4,
    parameter integer SETTLE_N = 4
) (
    input  wire        clk,
    input  wire        rst,
    input  wire [7:0]  addr,
    input  wire        prog_en,
    input  wire        rd_en,
    input  wire        sense_in,
    output wire        prog_strobe,
    output wire [31:0] row_sel,
    output wire [7:0]  col_sel,
    output wire        sense_en,
    output logic       dout,
    output wire        busy,
    output wire [31:0] row_n_o,
    output wire [7:0]  col_n_o
);

    localparam [1:0] S_IDLE   = 2'd0,
                     S_SEL    = 2'd1,
                     S_PULSE  = 2'd2,
                     S_SETTLE = 2'd3;

    logic [1:0]  state;
    logic        released;
    logic        armed;
    logic        prog_prev, rd_prev;
    logic [2:0]  cnt;
    logic [31:0] row_q;
    logic [7:0]  col_q;
    logic        prog_q, sense_q;

    wire prog_rise = prog_en & ~prog_prev;
    wire rd_rise   = rd_en & ~rd_prev;

    wire [4:0] addr_row = addr[7:3];
    wire [2:0] addr_col = addr[2:0];
    wire [31:0] row_n   = 32'd1 << addr_row;
    wire [7:0]  col_n   = 8'd1  << addr_col;

    assign row_n_o = row_n;
    assign col_n_o = col_n;

    always_ff @(posedge clk) begin
        if (rst) begin
            state     <= S_IDLE;
            released  <= 1'b0;
            armed     <= 1'b0;
            prog_prev <= 1'b1;
            rd_prev   <= 1'b1;
            cnt       <= 3'd0;
            row_q     <= 32'd0;
            col_q     <= 8'd0;
            prog_q    <= 1'b0;
            sense_q   <= 1'b0;
            dout      <= 1'b0;
        end else begin
            prog_prev <= prog_en;
            rd_prev   <= rd_en;
            released  <= 1'b1;
            armed     <= released;

            case (state)
                S_IDLE: begin
                    if (rd_rise) begin
                        row_q   <= row_n;
                        col_q   <= col_n;
                        sense_q <= 1'b1;
                        cnt     <= SETTLE_N[2:0] - 3'd1;
                        state   <= S_SETTLE;
                    end else if (prog_rise && armed) begin
                        row_q <= row_n;
                        col_q <= col_n;
                        state <= S_SEL;
                    end
                end
                S_SEL: begin
                    prog_q <= 1'b1;
                    cnt    <= PULSE_N[2:0] - 3'd1;
                    state  <= S_PULSE;
                end
                S_PULSE: begin
                    if (cnt == 3'd0) begin
                        prog_q <= 1'b0;
                        row_q  <= 32'd0;
                        col_q  <= 8'd0;
                        state  <= S_IDLE;
                    end else begin
                        cnt <= cnt - 3'd1;
                    end
                end
                S_SETTLE: begin
                    if (cnt == 3'd0) begin
                        dout    <= sense_in;
                        sense_q <= 1'b0;
                        row_q   <= 32'd0;
                        col_q   <= 8'd0;
                        state   <= S_IDLE;
                    end else begin
                        cnt <= cnt - 3'd1;
                    end
                end
            endcase
        end
    end

    assign prog_strobe = prog_q & ~rst;
    assign row_sel     = row_q  & {32{~rst}};
    assign col_sel     = col_q  & {8{~rst}};
    assign sense_en    = sense_q & ~rst;
    assign busy        = (state != S_IDLE) & ~rst;

endmodule


module efuse_256_b0_top (
    input  wire        clk,
    input  wire        rst_n,

    input  wire        spi_sclk,
    input  wire        spi_mosi,
    input  wire        spi_cs_n,
    output wire        miso_o,
    output wire        miso_oe,

    input  wire        sense_in,
    input  wire [7:0]  probe_addr_a,
    input  wire [7:0]  probe_addr_b,

    output wire        ctrl_rst,
    output wire [7:0]  ctrl_addr,
    output wire        ctrl_prog_en,
    output wire        ctrl_rd_en,
    output wire        ctrl_dout,
    output wire        ctrl_busy,
    output wire        prog_strobe,
    output wire [31:0] row_sel,
    output wire [7:0]  col_sel,
    output wire        sense_en,
    output wire [31:0] probe_row_a,
    output wire [7:0]  probe_col_a,
    output wire [31:0] probe_row_b,
    output wire [7:0]  probe_col_b
);

    assign probe_row_a = 32'd1 << probe_addr_a[7:3];
    assign probe_col_a = 8'd1  << probe_addr_a[2:0];
    assign probe_row_b = 32'd1 << probe_addr_b[7:3];
    assign probe_col_b = 8'd1  << probe_addr_b[2:0];

    efuse_spi_bridge_b0 u_bridge (
        .clk          (clk),
        .rst_n        (rst_n),
        .spi_sclk     (spi_sclk),
        .spi_mosi     (spi_mosi),
        .spi_cs_n     (spi_cs_n),
        .miso_o       (miso_o),
        .miso_oe      (miso_oe),
        .ctrl_rst     (ctrl_rst),
        .ctrl_addr    (ctrl_addr),
        .ctrl_prog_en (ctrl_prog_en),
        .ctrl_rd_en   (ctrl_rd_en),
        .ctrl_dout    (ctrl_dout),
        .ctrl_busy    (ctrl_busy)
    );

    efuse_otp_ctrl_b0 u_ctrl (
        .clk         (clk),
        .rst         (ctrl_rst),
        .addr        (ctrl_addr),
        .prog_en     (ctrl_prog_en),
        .rd_en       (ctrl_rd_en),
        .sense_in    (sense_in),
        .prog_strobe (prog_strobe),
        .row_sel     (row_sel),
        .col_sel     (col_sel),
        .sense_en    (sense_en),
        .dout        (ctrl_dout),
        .busy        (ctrl_busy),
        .row_n_o     (),
        .col_n_o     ()
    );

endmodule


// -----------------------------------------------------------------------------
// 3. Slot B `PDN_STEP_CTRL` (`0x50..0x52`), `CP_LOAD_CTRL` (`0x42`), & 16b LFSR
// -----------------------------------------------------------------------------
module pdn_cp_ctrl_b0 (
    input  wire        clk,
    input  wire        rst_n,

    input  wire [6:0]  aux_addr,
    input  wire [7:0]  aux_wdata,
    input  wire        aux_we,
    input  wire        pump_pgood_sync,

    output logic [7:0] aux_rdata,
    output wire        pump_en_o,
    output wire [5:0]  pump_load_sel_o,
    output wire [3:0]  pdn_load_en_o,
    output wire        pdn_phase_o,
    output wire [15:0] pdn_cnt_o,
    output wire [15:0] pdn_half_period_o,
    output wire [15:0] lfsr_o
);

    wire obs_sel  = (aux_addr[6:4] == 3'b010);
    wire pump_sel = (aux_addr[6:4] == 3'b100);
    wire pdn_sel  = (aux_addr[6:4] == 3'b101);

    // Charge-pump enable (`0x40`) & 6-bit HV load resistor bank (`0x42`)
    logic       pump_en;
    logic [5:0] pump_load_sel;
    always_ff @(posedge clk) begin
        if (!rst_n) begin
            pump_en       <= 1'b0;
            pump_load_sel <= 6'h00;
        end else if (aux_we && pump_sel) begin
            if (aux_addr[3:0] == 4'h0) begin
                pump_en <= aux_wdata[0];
            end else if (aux_addr[3:0] == 4'h2) begin
                pump_load_sel <= aux_wdata[5:0];
            end
        end
    end

    // `PDN_STEP_CTRL` (`0x50..0x52`)
    logic [3:0]  pdn_mask;
    logic        pdn_mod_en;
    logic [3:0]  pdn_div_sel;
    logic [15:0] pdn_cnt_q;
    logic        pdn_phase_q;

    always_ff @(posedge clk) begin
        if (!rst_n) begin
            pdn_mask    <= 4'h0;
            pdn_mod_en  <= 1'b0;
            pdn_div_sel <= 4'h0;
        end else if (aux_we && pdn_sel) begin
            if (aux_addr[3:0] == 4'h0) begin
                pdn_mask   <= aux_wdata[3:0];
                pdn_mod_en <= aux_wdata[4];
            end else if (aux_addr[3:0] == 4'h1) begin
                pdn_div_sel <= aux_wdata[3:0];
            end
        end
    end

    wire [15:0] pdn_half_period = (16'd1 << pdn_div_sel) - 16'd1;
    always_ff @(posedge clk) begin
        if (!rst_n) begin
            pdn_cnt_q   <= 16'd0;
            pdn_phase_q <= 1'b0;
        end else if (!pdn_mod_en) begin
            pdn_cnt_q   <= 16'd0;
            pdn_phase_q <= 1'b0;
        end else if (pdn_cnt_q >= pdn_half_period) begin
            pdn_cnt_q   <= 16'd0;
            pdn_phase_q <= ~pdn_phase_q;
        end else begin
            pdn_cnt_q   <= pdn_cnt_q + 16'd1;
        end
    end

    wire [3:0] pdn_load_en = pdn_mod_en ? (pdn_phase_q ? pdn_mask : 4'h0) : pdn_mask;

    // 16-bit maximal-length Galois LFSR (`x^16 + x^14 + x^13 + x^11 + 1`, tap `16'hB400`)
    logic [15:0] lfsr_q;
    wire  [15:0] lfsr_tap_mask = 16'hB400;
    always_ff @(posedge clk) begin
        if (!rst_n) begin
            lfsr_q <= 16'hACE1;
        end else if (pdn_mod_en) begin
            lfsr_q <= lfsr_q[0] ? ((lfsr_q >> 1) ^ lfsr_tap_mask) : (lfsr_q >> 1);
        end
    end

    always_comb begin
        aux_rdata = 8'h00;
        if (obs_sel && (aux_addr[3:0] == 4'h3)) begin
            aux_rdata = 8'hB0;
        end else if (pump_sel) begin
            case (aux_addr[3:0])
                4'h0:    aux_rdata = {7'b000_0000, pump_en};
                4'h1:    aux_rdata = {6'b00_0000, pump_en, pump_pgood_sync};
                4'h2:    aux_rdata = {2'b00, pump_load_sel};
                default: aux_rdata = 8'h00;
            endcase
        end else if (pdn_sel) begin
            case (aux_addr[3:0])
                4'h0:    aux_rdata = {2'b00, pdn_phase_q, pdn_mod_en, pdn_mask};
                4'h1:    aux_rdata = {4'b0000, pdn_div_sel};
                4'h2:    aux_rdata = {4'b0000, pdn_load_en};
                default: aux_rdata = 8'h00;
            endcase
        end
    end

    assign pump_en_o         = pump_en;
    assign pump_load_sel_o   = pump_load_sel;
    assign pdn_load_en_o     = pdn_load_en;
    assign pdn_phase_o       = pdn_phase_q;
    assign pdn_cnt_o         = pdn_cnt_q;
    assign pdn_half_period_o = pdn_half_period;
    assign lfsr_o            = lfsr_q;

endmodule

`default_nettype wire

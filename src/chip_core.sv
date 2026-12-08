// SPDX-License-Identifier: Apache-2.0
//
// chip_core: Release B.0 shared digital spine for gf180-ws-run3 (Slot B).
//
// Integrates the shared Mode-0 SPI peripherals on the 25 MHz die clock (`clk`):
//   1. `i_sel_reg` (`CS_N_SEL`, `bidir[8]`): drives the 13 committed selection
//      outputs (`ADDR[9:0]`, `MEAS_EN`, `RO_EN`, `RO_READ`) for `yield_mismatch_char_block`.
//   2. `i_spi_reg_bridge` (`CS_N_AUX`, `bidir[7]`): bridges 16-bit Mode-0 SPI
//      frames `{RW, ADDR[6:0], DATA[7:0]}` onto the on-die auxiliary register
//      map:
//        - `0x00 .. 0x0F` (`ADDR[6:4] == 3'b000`): `i_freq_counter` (`0x00..0x0A`)
//        - `0x10 .. 0x1F` (`ADDR[6:4] == 3'b001`): `i_cbcm_drive`   (`0x10..0x13`)
//        - `0x20 .. 0x2F` (`ADDR[6:4] == 3'b010`, spine observation & signature):
//            * `0x20`: `sel_reg` `ADDR[7:0]`
//            * `0x21`: `{3'b000, RO_READ, RO_EN, MEAS_EN, ADDR[9:8]}`
//            * `0x22`: `{pump_en, pump_pgood, af_busy, ef_busy, ef_dout, cbcm_phi2, cbcm_phi1, freq_done}`
//            * `0x23`: `8'hB0` (Slot B Release B.0 die signature)
//        - `0x30 .. 0x3F` (`ADDR[6:4] == 3'b011`): `i_current_adc_aux_regs` (`0x30..0x34`)
//        - `0x40 .. 0x4F` (`ADDR[6:4] == 3'b100`): `i_charge_pump` (`0x40..0x41`) + `i_charge_pump_load` (`0x42`)
//        - `0x50 .. 0x5F` (`ADDR[6:4] == 3'b101`): `PDN step-load` step-load controller (`0x50..0x52`)
//
// `cbcm_drive.phi1` feeds `freq_counter.osc_in[0]` as an on-die silicon self-
// test loop (`osc_in[7:1]` tied low until oscillator macros connect in A.2).

`default_nettype none

module chip_core #(
    parameter integer NUM_INPUT_PADS  = 12,
    parameter integer NUM_BIDIR_PADS  = 13,
    parameter integer NUM_ANALOG_PADS = 20,
    parameter integer NUM_HV_PADS     = 9
) (
    `ifdef USE_POWER_PINS
    inout  wire VDD,
    inout  wire VSS,
    `endif

    input  wire clk,       // 25 MHz die clock (south 1: CLK)
    input  wire rst_n,     // active-low reset pad (south 2: RST_N)

    input  wire [NUM_INPUT_PADS-1:0] input_in,   // Input value
    output wire [NUM_INPUT_PADS-1:0] input_pu,   // Pull-up
    output wire [NUM_INPUT_PADS-1:0] input_pd,   // Pull-down

    input  wire [NUM_BIDIR_PADS-1:0] bidir_in,   // Input value
    output wire [NUM_BIDIR_PADS-1:0] bidir_out,  // Output value
    output wire [NUM_BIDIR_PADS-1:0] bidir_oe,   // Output enable
    output wire [NUM_BIDIR_PADS-1:0] bidir_cs,   // Input type (0=CMOS, 1=Schmitt)
    output wire [NUM_BIDIR_PADS-1:0] bidir_sl,   // Slew rate (0=fast, 1=slow)
    output wire [NUM_BIDIR_PADS-1:0] bidir_ie,   // Input enable
    output wire [NUM_BIDIR_PADS-1:0] bidir_pu,   // Pull-up
    output wire [NUM_BIDIR_PADS-1:0] bidir_pd,   // Pull-down

    inout  wire [NUM_ANALOG_PADS-1:0] analog     // Analog / guarded bus
    `ifdef SLOT_1X1
    , inout wire [NUM_HV_PADS-1:0]    hv         // Bare above-3.3 V pads
    `endif
);

    // Local indices into `bidir_*` (`src/chip_top.sv` & `floorplan/pads.csv`)
    localparam integer PAD_RO_OUT   = 0;  // south 3: cryo-char RO_OUT (output)
    localparam integer PAD_READY    = 1;  // south 4: cryo-char READY  (output)
    localparam integer PAD_SPI_SCLK = 2;  // south 5: shared SPI_SCLK  (input)
    localparam integer PAD_SPI_MOSI = 3;  // south 6: shared SPI_MOSI  (input)
    localparam integer PAD_SPI_MISO = 4;  // south 7: shared SPI_MISO  (tri-state output)
    localparam integer PAD_CS_N_AF  = 5;  // south 8: antifuse CS_N_AF (input, pull-up)
    localparam integer PAD_CS_N_EF  = 6;  // south 10: efuse CS_N_EF   (input, pull-up)
    localparam integer PAD_CS_N_AUX = 7;  // south 11: shared CS_N_AUX (input, pull-up)
    localparam integer PAD_CS_N_SEL = 8;  // south 12: shared CS_N_SEL (input, pull-up)
    localparam integer PAD_CS_N_RF  = 9;  // south 13: rf-char CS_N_RF (input, pull-up)
    localparam integer PAD_BUSY_AF  = 10; // south 14: antifuse BUSY_AF (output)

    // Local indices into `analog` (`src/chip_top.sv` & `floorplan/pads.csv`)
    // North guarded Kelvin measurement bus (`analog[2]`=VCLAMP, `analog[3]`=IREF stay east-side)
    localparam integer ANA_F1    = 0;   // north 2:  \analog[0].pad
    localparam integer ANA_S1    = 1;   // north 1:  \analog[1].pad
    localparam integer ANA_GUARD = 4;   // north 10: \bidir[33].pad (retyped analog)
    localparam integer ANA_S4    = 5;   // north 8:  \bidir[34].pad (retyped analog)
    localparam integer ANA_F4    = 6;   // north 7:  \bidir[35].pad (retyped analog)
    localparam integer ANA_S3    = 7;   // north 6:  \bidir[36].pad (retyped analog)
    localparam integer ANA_F3    = 8;   // north 5:  \bidir[37].pad (retyped analog)
    localparam integer ANA_S2    = 9;   // north 4:  \bidir[38].pad (retyped analog)
    localparam integer ANA_F2    = 10;  // north 3:  \bidir[39].pad (retyped analog)
    localparam integer ANA_ADC_VBIAS = 18; // south 16: \bidir[12].pad (retyped analog)
    localparam integer ANA_ADC_IN    = 19; // south 17: \bidir[13].pad (retyped analog)

    // Two-flop reset synchronizer (async assert, sync release in 25 MHz CLK domain)
    (* ASYNC_REG = "TRUE" *) logic rst_n_meta, rst_n_sync;

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            rst_n_meta <= 1'b0;
            rst_n_sync <= 1'b0;
        end else begin
            rst_n_meta <= 1'b1;
            rst_n_sync <= rst_n_meta;
        end
    end

    wire spi_sclk = bidir_in[PAD_SPI_SCLK];
    wire spi_mosi = bidir_in[PAD_SPI_MOSI];
    wire cs_n_af  = bidir_in[PAD_CS_N_AF];
    wire cs_n_ef  = bidir_in[PAD_CS_N_EF];
    wire cs_n_aux = bidir_in[PAD_CS_N_AUX];
    wire cs_n_sel = bidir_in[PAD_CS_N_SEL];
    wire cs_n_rf  = bidir_in[PAD_CS_N_RF];

    // 1. Select register (`CS_N_SEL`)
    wire       sel_miso;
    wire       sel_miso_oe;
    wire [9:0] sel_addr;
    wire       sel_meas_en;
    wire       sel_ro_en;
    wire       sel_ro_read;

    sel_reg i_sel_reg (
        .clk       (clk),
        .rst_n     (rst_n_sync),
        .spi_sclk  (spi_sclk),
        .spi_mosi  (spi_mosi),
        .spi_cs_n  (cs_n_sel),
        .miso_o    (sel_miso),
        .miso_oe   (sel_miso_oe),
        .addr_o    (sel_addr),
        .meas_en_o (sel_meas_en),
        .ro_en_o   (sel_ro_en),
        .ro_read_o (sel_ro_read)
    );

    // 2. Auxiliary SPI register bridge (`CS_N_AUX`)
    wire       aux_miso;
    wire       aux_miso_oe;
    wire [6:0] aux_addr;
    wire [7:0] aux_wdata;
    wire       aux_we;
    wire [7:0] aux_rdata;

    spi_reg_bridge i_spi_reg_bridge (
        .clk       (clk),
        .rst_n     (rst_n_sync),
        .spi_sclk  (spi_sclk),
        .spi_mosi  (spi_mosi),
        .spi_cs_n  (cs_n_aux),
        .miso_o    (aux_miso),
        .miso_oe   (aux_miso_oe),
        .reg_addr  (aux_addr),
        .reg_wdata (aux_wdata),
        .reg_we    (aux_we),
        .reg_rdata (aux_rdata)
    );

    wire [6:0] sub_addr  = {3'b000, aux_addr[3:0]};
    wire       freq_sel  = (aux_addr[6:4] == 3'b000);
    wire       cbcm_sel  = (aux_addr[6:4] == 3'b001);
    wire       obs_sel   = (aux_addr[6:4] == 3'b010);
    wire       adc_sel   = (aux_addr[6:4] == 3'b011);
    wire       pump_sel  = (aux_addr[6:4] == 3'b100);
    wire       pdn_sel   = (aux_addr[6:4] == 3'b101);

    // 3. Shared CBCM non-overlapping two-phase clock generator (`0x10..0x13`)
    wire [7:0] cbcm_rdata;
    wire       cbcm_phi1;
    wire       cbcm_phi2;

    cbcm_drive i_cbcm_drive (
        .clk   (clk),
        .rst_n (rst_n_sync),
        .addr  (sub_addr),
        .wdata (aux_wdata),
        .we    (aux_we & cbcm_sel),
        .rdata (cbcm_rdata),
        .phi1  (cbcm_phi1),
        .phi2  (cbcm_phi2)
    );

    // 3b. Slot B wafer-level characterization block (`yield_mismatch_char_block`, 3048 x 1300 um)
    //     + `PDN step-load` controller (`CS_N_AUX` `0x50..0x52`):
    //       - `0x50` `[3:0]` = 4-bit binary step-load mask (`1, 2, 4, 8` unit legs)
    //       - `0x50` `[5:4]` = mode (`2'b00` static DC, `2'b01` `2^div` square-wave,
    //                                `2'b10` `2^div` 16-bit maximal-length Galois LFSR PRBS)
    //       - `0x51` `[3:0]` = divider exponent `div` (`2^div` `CLK` cycles per step)
    //       - `0x52` `[3:0]` = live modulated `pdn_load_en` driven into `yield_mismatch_char_block`
    logic [3:0]  pdn_mask;
    logic [1:0]  pdn_mode_q;
    logic [3:0]  pdn_div_sel;
    logic [15:0] pdn_cnt_q;
    logic        pdn_phase_q;
    logic [15:0] pdn_lfsr_q;

    always_ff @(posedge clk or negedge rst_n_sync) begin
        if (!rst_n_sync) begin
            pdn_mask    <= 4'h0;
            pdn_mode_q  <= 2'b00;
            pdn_div_sel <= 4'h0;
        end else if (aux_we && pdn_sel) begin
            if (aux_addr[3:0] == 4'h0) begin
                pdn_mask   <= aux_wdata[3:0];
                pdn_mode_q <= aux_wdata[5:4];
            end else if (aux_addr[3:0] == 4'h1) begin
                pdn_div_sel <= aux_wdata[3:0];
            end
        end
    end

    wire [15:0] pdn_half_period = (16'd1 << pdn_div_sel) - 16'd1;
    // Maximal-length 16-bit Galois LFSR (`x^16 + x^14 + x^13 + x^11 + 1`, period `65,535`, mask `16'hB400`)
    wire        pdn_lfsr_bit  = pdn_lfsr_q[0];
    wire [15:0] pdn_lfsr_next = (pdn_lfsr_q == 16'h0000)
        ? 16'hACE1
        : ((pdn_lfsr_q >> 1) ^ (pdn_lfsr_bit ? 16'hB400 : 16'h0000));

    always_ff @(posedge clk or negedge rst_n_sync) begin
        if (!rst_n_sync) begin
            pdn_cnt_q   <= 16'd0;
            pdn_phase_q <= 1'b0;
            pdn_lfsr_q  <= 16'hACE1;
        end else if (aux_we && pdn_sel && (aux_addr[3:0] == 4'h0)) begin
            pdn_cnt_q   <= 16'd0;
            pdn_phase_q <= 1'b0;
            pdn_lfsr_q  <= 16'hACE1;
        end else if (pdn_mode_q == 2'b01) begin
            pdn_lfsr_q <= 16'hACE1;
            if (pdn_cnt_q >= pdn_half_period) begin
                pdn_cnt_q   <= 16'd0;
                pdn_phase_q <= ~pdn_phase_q;
            end else begin
                pdn_cnt_q   <= pdn_cnt_q + 16'd1;
            end
        end else if (pdn_mode_q == 2'b10) begin
            pdn_phase_q <= 1'b0;
            if (pdn_cnt_q >= pdn_half_period) begin
                pdn_cnt_q  <= 16'd0;
                pdn_lfsr_q <= pdn_lfsr_next;
            end else begin
                pdn_cnt_q  <= pdn_cnt_q + 16'd1;
            end
        end else begin
            pdn_cnt_q   <= 16'd0;
            pdn_phase_q <= 1'b0;
            pdn_lfsr_q  <= 16'hACE1;
        end
    end

    wire [3:0] pdn_load_en = (pdn_mode_q == 2'b00) ? pdn_mask :
                             (pdn_mode_q == 2'b01) ? (pdn_phase_q  ? pdn_mask : 4'h0) :
                             (pdn_mode_q == 2'b10) ? (pdn_lfsr_bit ? pdn_mask : 4'h0) : 4'h0;

    wire cryo_ro_out;
    wire cryo_ready;

    yield_mismatch_char_block i_yield_char (
        `ifdef USE_POWER_PINS
        .VDD         (VDD),
        .VSS         (VSS),
        `endif
        .CLK         (clk),
        .RST_N       (rst_n_sync),
        .ADDR        (sel_addr),
        .MEAS_EN     (sel_meas_en),
        .RO_EN       (sel_ro_en),
        .RO_READ     (sel_ro_read),
        .PDN_LOAD_EN (pdn_load_en),
        .RO_OUT      (cryo_ro_out),
        .READY       (cryo_ready),
        .S1          (analog[ANA_S1]),
        .F1          (analog[ANA_F1]),
        .F2          (analog[ANA_F2]),
        .S2          (analog[ANA_S2]),
        .F3          (analog[ANA_F3]),
        .S3          (analog[ANA_S3]),
        .F4          (analog[ANA_F4]),
        .S4          (analog[ANA_S4]),
        .GUARD       (analog[ANA_GUARD])
    );

    // 4. Shared 250 MHz gated frequency counter (`0x00..0x0A`)
    // Ch 0: `cbcm_phi1`; Ch 1..2: `rf_char_block` `ro3v3_out` & `ro6v0_out`;
    // Ch 3: `current_adc` `adc_fout`; Ch 4: `cryo_char_block` `cryo_ro_out`;
    // Ch 5: `rf_char_block` v2 `rf_osc_out` (post-divider 32:1 RF oscillator mux).
    wire [7:0] freq_rdata;
    wire       freq_done;
    wire       rf_ro3v3_out;
    wire       rf_ro6v0_out;
    wire       rf_osc_out;
    wire       adc_fout;

    freq_counter #(
        .N_IN (8)
    ) i_freq_counter (
        .clk    (clk),
        .rst_n  (rst_n_sync),
        .addr   (sub_addr),
        .wdata  (aux_wdata),
        .we     (aux_we & freq_sel),
        .rdata  (freq_rdata),
        .osc_in ({2'b00, rf_osc_out, cryo_ro_out, adc_fout, rf_ro6v0_out, rf_ro3v3_out, cbcm_phi1}),
        .done   (freq_done)
    );

    // 5. P4 eFuse OTP 32x8 256-bit statistical array (`CS_N_EF` + `east 11` bare 5 V `VPROG` pad)
    wire        ef_miso;
    wire        ef_miso_oe;
    wire        ef_ctrl_rst;
    wire [7:0]  ef_ctrl_addr;
    wire        ef_ctrl_prog_en;
    wire        ef_ctrl_rd_en;
    wire        ef_ctrl_dout;
    wire        ef_ctrl_busy;
    wire        ef_prog_strobe;
    wire [31:0] ef_row_sel;
    wire [7:0]  ef_col_sel;
    wire        ef_sense_en;
    wire        ef_sense_out;

    efuse_spi_bridge i_efuse_spi_bridge (
        .clk          (clk),
        .rst_n        (rst_n_sync),
        .spi_sclk     (spi_sclk),
        .spi_mosi     (spi_mosi),
        .spi_cs_n     (cs_n_ef),
        .miso_o       (ef_miso),
        .miso_oe      (ef_miso_oe),
        .ctrl_rst     (ef_ctrl_rst),
        .ctrl_addr    (ef_ctrl_addr),
        .ctrl_prog_en (ef_ctrl_prog_en),
        .ctrl_rd_en   (ef_ctrl_rd_en),
        .ctrl_dout    (ef_ctrl_dout),
        .ctrl_busy    (ef_ctrl_busy)
    );

    efuse_otp_ctrl i_efuse_ctrl (
        `ifdef USE_POWER_PINS
        .VDD         (VDD),
        .VSS         (VSS),
        `endif
        .clk         (clk),
        .rst         (ef_ctrl_rst),
        .addr        (ef_ctrl_addr),
        .prog_en     (ef_ctrl_prog_en),
        .rd_en       (ef_ctrl_rd_en),
        .sense_in    (ef_sense_out),
        .prog_strobe (ef_prog_strobe),
        .row_sel     (ef_row_sel),
        .col_sel     (ef_col_sel),
        .sense_en    (ef_sense_en),
        .dout        (ef_ctrl_dout),
        .busy        (ef_ctrl_busy)
    );

    `ifndef SLOT_1X1
    wire ef_vprog_unconn;
    `endif

    efuse_otp_array i_efuse_array (
        `ifdef USE_POWER_PINS
        .VDD         (VDD),
        .VSS         (VSS),
        `endif
        `ifdef SLOT_1X1
        .VPROG       (hv[4]),
        `else
        .VPROG       (ef_vprog_unconn),
        `endif
        .clk         (clk),
        .sense_en    (ef_sense_en),
        .prog_strobe (ef_prog_strobe),
        .row_sel     (ef_row_sel),
        .col_sel     (ef_col_sel),
        .sense_out   (ef_sense_out)
    );

    // 6. P1a antifuse OTP 352-cell `region_i` macro (`CS_N_AF`, `BUSY_AF`, 8 analog + 7 bare-HV pads)
    wire af_miso;
    wire af_miso_oe;
    wire af_busy;

    `ifndef SLOT_1X1
    wire af_vpp_unconn;
    wire af_vddh_i_unconn;
    wire af_vddh_ii_unconn;
    wire af_vddh_iii_unconn;
    wire af_blg_i_unconn;
    wire af_blg_ii_unconn;
    wire af_blg_iii_unconn;
    `endif

    antifuse_macro i_antifuse (
        `ifdef USE_POWER_PINS
        .VDD        (VDD),
        .VSS        (VSS),
        `endif
        .clk        (clk),
        .rst_n      (rst_n_sync),
        .sclk       (spi_sclk),
        .mosi       (spi_mosi),
        .miso       (af_miso),
        .miso_oe    (af_miso_oe),
        .cs_n       (cs_n_af),
        .busy       (af_busy),
        `ifdef SLOT_1X1
        .VPP        (hv[0]),
        .VDDH_I     (hv[1]),
        .VDDH_II    (hv[2]),
        .VDDH_III   (hv[3]),
        `else
        .VPP        (af_vpp_unconn),
        .VDDH_I     (af_vddh_i_unconn),
        .VDDH_II    (af_vddh_ii_unconn),
        .VDDH_III   (af_vddh_iii_unconn),
        `endif
        .VCLAMP     (analog[2]),
        .IREF       (analog[3]),
        .LEG_VDD    (analog[12]),
        .VDDL       (analog[13]),
        .VSS_ANALOG (analog[14]),
        .PLG_I      (analog[15]),
        `ifdef SLOT_1X1
        .BLG_I_MON  (hv[6]),
        `else
        .BLG_I_MON  (af_blg_i_unconn),
        `endif
        .PLG_II     (analog[16]),
        `ifdef SLOT_1X1
        .BLG_II     (hv[7]),
        `else
        .BLG_II     (af_blg_ii_unconn),
        `endif
        .PLG_III    (analog[17]),
        `ifdef SLOT_1X1
        .BLG_III    (hv[8])
        `else
        .BLG_III    (af_blg_iii_unconn)
        `endif
    );

    // 7. P3 high-voltage charge pump (`CS_N_AUX` `0x40..0x41`, `east 12` `PUMP_OUT`, `east 13` `PUMP_PGOOD`)
    //    + 6-bit SPI-switched HV meander resistor load bank (`charge_pump_load_macro`, `CS_N_AUX` `0x42`)
    logic       pump_en;
    logic [5:0] pump_load_sel;
    always_ff @(posedge clk or negedge rst_n_sync) begin
        if (!rst_n_sync) begin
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

    `ifndef SLOT_1X1
    wire cp_vout_unconn;
    `endif

    charge_pump_5v_compact_macro i_charge_pump (
        `ifdef USE_POWER_PINS
        .vdd   (VDD),
        .vss   (VSS),
        `endif
        .en    (pump_en),
        `ifdef SLOT_1X1
        .vout  (hv[5]),
        `else
        .vout  (cp_vout_unconn),
        `endif
        .pgood (analog[11])
    );

    charge_pump_load_macro i_charge_pump_load (
        `ifdef USE_POWER_PINS
        .VDD      (VDD),
        .VSS      (VSS),
        `endif
        `ifdef SLOT_1X1
        .PUMP_OUT (hv[5]),
        `else
        .PUMP_OUT (cp_vout_unconn),
        `endif
        .load_sel (pump_load_sel)
    );

    (* ASYNC_REG = "TRUE" *) logic pump_pgood_meta, pump_pgood_sync;
    always_ff @(posedge clk or negedge rst_n_sync) begin
        if (!rst_n_sync) begin
            pump_pgood_meta <= 1'b0;
            pump_pgood_sync <= 1'b0;
        end else begin
            pump_pgood_meta <= analog[11];
            pump_pgood_sync <= pump_pgood_meta;
        end
    end

    // 8. P2b RF characterization MVP slice (`CS_N_RF` `rf_sel_reg` + `rf_char_block`)
    wire       rf_miso;
    wire       rf_miso_oe;
    wire       rf_meas_en;
    wire       rf_ro3v3_en;
    wire       rf_ro6v0_en;
    wire       rf_cal_en;
    wire [7:0] rf_dut_sel;

    rf_sel_reg i_rf_sel_reg (
        .clk        (clk),
        .rst_n      (rst_n_sync),
        .spi_sclk   (spi_sclk),
        .spi_mosi   (spi_mosi),
        .spi_cs_n   (cs_n_rf),
        .miso_o     (rf_miso),
        .miso_oe    (rf_miso_oe),
        .meas_en_o  (rf_meas_en),
        .ro3v3_en_o (rf_ro3v3_en),
        .ro6v0_en_o (rf_ro6v0_en),
        .cal_en_o   (rf_cal_en),
        .dut_sel_o  (rf_dut_sel)
    );

    // Leave `rf_char_block` passive/probe & local Kelvin taps explicitly unconnected
    // (`IGNORE_DISCONNECTED_MODULES` in LibreLane) so `rf_char_block`'s internal `rm2`
    // `Rkelvin` / `Rguard_chk` shunts never short shared `F1..S4`/`GUARD` pads and Yosys emits zero 1-pin nets.
    rf_char_block i_rf_char (
        `ifdef USE_POWER_PINS
        .VDD         (VDD),
        .VSS         (VSS),
        `endif
        .ms_m2_fp    (),
        .ms_m2_sp    (),
        .ms_m2_fn    (),
        .ms_m2_sn    (),
        .ms_m3_fp    (),
        .ms_m3_sp    (),
        .ms_m3_fn    (),
        .ms_m3_sn    (),
        .ms_m4_fp    (),
        .ms_m4_sp    (),
        .ms_m4_fn    (),
        .ms_m4_sn    (),
        .ms_m5_fp    (),
        .ms_m5_sp    (),
        .ms_m5_fn    (),
        .ms_m5_sn    (),
        .mc_m2_af    (),
        .mc_m2_as    (),
        .mc_m2_bs    (),
        .mc_m2_bf    (),
        .mc_m3_af    (),
        .mc_m3_as    (),
        .mc_m3_bs    (),
        .mc_m3_bf    (),
        .mc_m4_af    (),
        .mc_m4_as    (),
        .mc_m4_bs    (),
        .mc_m4_bf    (),
        .mc_m5_af    (),
        .mc_m5_as    (),
        .mc_m5_bs    (),
        .mc_m5_bf    (),
        .mim10_top   (),
        .mim25_top   (),
        .def_mim_bot (),
        .def_mim_top (),
        .def_go3_top (),
        .def_go6_top (),
        .ro3v3_out   (rf_ro3v3_out),
        .ro3v3_en    (rf_ro3v3_en),
        .ro6v0_out   (rf_ro6v0_out),
        .ro6v0_en    (rf_ro6v0_en),
        .meas_en     (rf_meas_en),
        .dut_sel     (rf_dut_sel),
        .v_bias_s    (),
        .v_cbcm_dut  (),
        .v_cbcm_ref  (),
        .r_ppoly_a   (),
        .r_ppoly_b   (),
        .r_1k_a      (),
        .r_1k_b      (),
        .rf_osc_out  (rf_osc_out),
        .t3v_gm_d    (),
        .t3v_gm_g    (),
        .t6v_gm_d    (),
        .t6v_gm_g    (),
        .cal_en      (rf_cal_en),
        .v_sub_bias  (),
        .sub_det_out (),
        .v_ctrl      (),
        .gm_rep_d    (),
        .gm_rep_g    (),
        .cbcm_phi1   (cbcm_phi1 & rf_meas_en),
        .cbcm_phi2   (cbcm_phi2 & rf_meas_en),
        .F1          (),
        .S1          (),
        .S2          (),
        .F2          (),
        .F3          (),
        .S3          (),
        .S4          (),
        .F4          (),
        .GUARD       (),
        .GUARD_SENSE ()
    );

    // 9. P1b current-to-digital converter (`CS_N_AUX` `0x30..0x34`, `south 16` `ADC_VBIAS`, `south 17` `ADC_IN`)
    wire [7:0]  adc_rdata;
    wire        adc_busy;
    wire        adc_done;
    wire        adc_ovf;
    wire [14:0] adc_count;
    wire        adc_rst_sw;
    wire        adc_range_r2;
    wire        adc_comp_clk;
    wire        adc_comp_out;
    wire        adc_comp_outb;

    current_adc_aux_regs i_current_adc_aux_regs (
        .clk       (clk),
        .rst_n     (rst_n_sync),
        .addr      (sub_addr),
        .wdata     (aux_wdata),
        .we        (aux_we & adc_sel),
        .rdata     (adc_rdata),
        .f_out     (adc_fout),
        .busy      (adc_busy),
        .done      (adc_done),
        .ovf       (adc_ovf),
        .count     (adc_count),
        .rst_sw    (adc_rst_sw),
        .range_r2  (adc_range_r2),
        .comp_clk  (adc_comp_clk),
        .comp_out  (adc_comp_out),
        .comp_outb (adc_comp_outb)
    );

    `ifndef SLOT_1X1
    wire adc_vbias_unconn;
    wire adc_iin_unconn;
    `endif

    current_adc_macro i_current_adc_macro (
        `ifdef USE_POWER_PINS
        .VDD       (VDD),
        .VSS       (VSS),
        `endif
        `ifdef SLOT_1X1
        .i_in      (analog[ANA_ADC_IN]),
        .vbias     (analog[ANA_ADC_VBIAS]),
        `else
        .i_in      (adc_iin_unconn),
        .vbias     (adc_vbias_unconn),
        `endif
        .rst_sw    (adc_rst_sw),
        .range_r2  (adc_range_r2),
        .comp_clk  (adc_comp_clk),
        .comp_out  (adc_comp_out),
        .comp_outb (adc_comp_outb)
    );

    // Spine oscillator scope monitor mux on `PAD_RO_OUT` (`CS_N_AUX` `0x27`):
    //   - Default (`ro_mon_en == 0`) AND whenever `cryo-char` RO is active (`sel_ro_en == 1`):
    //     `PAD_RO_OUT` (`bidir[0]`) forwards `cryo_ro_out` directly.
    //   - When `ro_mon_en == 1 && !sel_ro_en`: forwards selected spine oscillator
    //     (`0=cbcm_phi1`, `1=rf_ro3v3_out`, `2=rf_ro6v0_out`, `3=adc_fout`, `4=rf_osc_out`).
    logic       ro_mon_en;
    logic [2:0] ro_mon_sel;
    always_ff @(posedge clk or negedge rst_n_sync) begin
        if (!rst_n_sync) begin
            ro_mon_en  <= 1'b0;
            ro_mon_sel <= 3'd0;
        end else if (aux_we && obs_sel && (aux_addr[3:0] == 4'h7)) begin
            ro_mon_en  <= aux_wdata[0];
            ro_mon_sel <= aux_wdata[3:1];
        end
    end

    logic spine_ro_mon;
    always_comb begin
        case (ro_mon_sel)
            3'd0:    spine_ro_mon = cbcm_phi1;
            3'd1:    spine_ro_mon = rf_ro3v3_out;
            3'd2:    spine_ro_mon = rf_ro6v0_out;
            3'd3:    spine_ro_mon = adc_fout;
            3'd4:    spine_ro_mon = rf_osc_out;
            default: spine_ro_mon = cryo_ro_out;
        endcase
    end
    wire ro_out_pad = (ro_mon_en && !sel_ro_en) ? spine_ro_mon : cryo_ro_out;

    // Auxiliary readback mux (`0x00..0x0F` freq_counter, `0x10..0x1F` cbcm_drive,
    // `0x20..0x27` spine observation & die signature, `0x30..0x34` P1b current_adc,
    // `0x40..0x41` P3 charge pump)
    wire [7:0] obs_sel0  = sel_addr[7:0];
    wire [7:0] obs_sel1  = {3'b000, sel_ro_read, sel_ro_en, sel_meas_en, sel_addr[9:8]};
    wire [7:0] obs_stat  = {pump_en, pump_pgood_sync, af_busy, ef_ctrl_busy, ef_ctrl_dout, cbcm_phi2, cbcm_phi1, freq_done};
    wire [7:0] obs_rf0   = {4'b0000, rf_cal_en, rf_ro6v0_en, rf_ro3v3_en, rf_meas_en};
    wire [7:0] obs_rf1   = rf_dut_sel;
    wire [7:0] obs_a2    = {4'b0000, adc_busy, adc_ovf, adc_done, cryo_ready};
    wire [7:0] obs_romon = {4'b0000, ro_mon_sel, ro_mon_en};
    wire [7:0] pump_ctrl = {7'b000_0000, pump_en};
    wire [7:0] pump_stat = {6'b00_0000, pump_en, pump_pgood_sync};
    wire [7:0] pump_load = {2'b00, pump_load_sel};
    wire [7:0] pdn_ctrl  = {2'b00, pdn_mode_q, pdn_mask};
    wire [7:0] pdn_div   = {4'b0000, pdn_div_sel};
    wire [7:0] pdn_live  = {4'b0000, pdn_load_en};

    function automatic [7:0] mux_aux_rdata(
        input logic       is_freq,
        input logic       is_cbcm,
        input logic       is_obs,
        input logic       is_adc,
        input logic       is_pump,
        input logic       is_pdn,
        input logic [3:0] low_addr,
        input logic [7:0] r_freq,
        input logic [7:0] r_cbcm,
        input logic [7:0] r_obs0,
        input logic [7:0] r_obs1,
        input logic [7:0] r_stat,
        input logic [7:0] r_rf0,
        input logic [7:0] r_rf1,
        input logic [7:0] r_a2,
        input logic [7:0] r_romon,
        input logic [7:0] r_adc,
        input logic [7:0] r_pctrl,
        input logic [7:0] r_pstat,
        input logic [7:0] r_pload,
        input logic [7:0] r_pdn_ctrl,
        input logic [7:0] r_pdn_div,
        input logic [7:0] r_pdn_live
    );
        if (is_freq) begin
            mux_aux_rdata = r_freq;
        end else if (is_cbcm) begin
            mux_aux_rdata = r_cbcm;
        end else if (is_obs) begin
            case (low_addr)
                4'h0:    mux_aux_rdata = r_obs0;
                4'h1:    mux_aux_rdata = r_obs1;
                4'h2:    mux_aux_rdata = r_stat;
                4'h3:    mux_aux_rdata = 8'hB0;
                4'h4:    mux_aux_rdata = r_rf0;
                4'h5:    mux_aux_rdata = r_rf1;
                4'h6:    mux_aux_rdata = r_a2;
                4'h7:    mux_aux_rdata = r_romon;
                default: mux_aux_rdata = 8'h00;
            endcase
        end else if (is_adc) begin
            mux_aux_rdata = r_adc;
        end else if (is_pump) begin
            case (low_addr)
                4'h0:    mux_aux_rdata = r_pctrl;
                4'h1:    mux_aux_rdata = r_pstat;
                4'h2:    mux_aux_rdata = r_pload;
                default: mux_aux_rdata = 8'h00;
            endcase
        end else if (is_pdn) begin
            case (low_addr)
                4'h0:    mux_aux_rdata = r_pdn_ctrl;
                4'h1:    mux_aux_rdata = r_pdn_div;
                4'h2:    mux_aux_rdata = r_pdn_live;
                default: mux_aux_rdata = 8'h00;
            endcase
        end else begin
            mux_aux_rdata = 8'h00;
        end
    endfunction

    assign aux_rdata = mux_aux_rdata(
        freq_sel,
        cbcm_sel,
        obs_sel,
        adc_sel,
        pump_sel,
        pdn_sel,
        aux_addr[3:0],
        freq_rdata,
        cbcm_rdata,
        obs_sel0,
        obs_sel1,
        obs_stat,
        obs_rf0,
        obs_rf1,
        obs_a2,
        obs_romon,
        adc_rdata,
        pump_ctrl,
        pump_stat,
        pump_load,
        pdn_ctrl,
        pdn_div,
        pdn_live
    );

    // Pad controls:
    // - 12 freed west input pads: weak pull-down on silicon so unbonded inputs never float
    assign input_pu = '0;
    assign input_pd = {NUM_INPUT_PADS{1'b1}};

    // - Shared SPI_MISO (`bidir[4]`): driven only when CS_N_SEL, CS_N_AUX, CS_N_EF, CS_N_AF, or CS_N_RF is active
    wire spi_miso_oe  = sel_miso_oe | aux_miso_oe | ef_miso_oe | af_miso_oe | rf_miso_oe;
    wire spi_miso_out = sel_miso_oe ? sel_miso :
                        aux_miso_oe ? aux_miso :
                        ef_miso_oe  ? ef_miso  :
                        af_miso_oe  ? af_miso  :
                        rf_miso_oe  ? rf_miso  : 1'b0;

    // Bit-exact pad controls for `[NUM_BIDIR_PADS-1:11 spares, 10 BUSY_AF, 9:5 CS_N_*, 4 MISO, 3:2 MOSI/SCLK, 1:0 READY/RO_OUT]`
    wire [NUM_BIDIR_PADS-1:0] pad_out = {{(NUM_BIDIR_PADS-11){1'b0}}, af_busy, 5'b00000, spi_miso_out, 2'b00, cryo_ready, ro_out_pad};
    wire [NUM_BIDIR_PADS-1:0] pad_oe  = {{(NUM_BIDIR_PADS-11){1'b0}}, 1'b1, 5'b00000, spi_miso_oe, 2'b00, 2'b11};
    wire [NUM_BIDIR_PADS-1:0] pad_pu  = {{(NUM_BIDIR_PADS-11){1'b0}}, 1'b0, 5'b11111, 5'b00000};
    wire [NUM_BIDIR_PADS-1:0] pad_pd  = {{(NUM_BIDIR_PADS-11){1'b1}}, 1'b0, 5'b00000, 1'b0, 2'b11, 2'b00};

    assign bidir_out = pad_out;
    assign bidir_oe  = pad_oe;
    assign bidir_ie  = ~pad_oe;
    assign bidir_cs  = '0;
    assign bidir_sl  = '0;
    assign bidir_pu  = pad_pu;
    assign bidir_pd  = pad_pd;

    // Tie unused spare/output pad receivers cleanly for lint
    wire _unused = &{
        1'b0,
        adc_count,
        input_in,
        bidir_in[NUM_BIDIR_PADS-1:11],
        bidir_in[PAD_BUSY_AF],
        bidir_in[PAD_SPI_MISO],
        bidir_in[PAD_READY],
        bidir_in[PAD_RO_OUT]
    };

endmodule

`default_nettype wire

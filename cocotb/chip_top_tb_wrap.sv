// SPDX-License-Identifier: Apache-2.0
//
// Simulation wrapper around `chip_top` exposing per-bit tri-state host drivers
// and 4-state monitors (`0`, `1`, `z`, `x`) on `input_PAD` and `bidir_PAD` so
// cocotb can drive host pins (`SPI_SCLK`, `SPI_MOSI`, `CS_N_*`) while observing
// `SPI_MISO` high-Z tri-state, `RO_OUT`/`READY` outputs, and internal pad pulls.

`default_nettype none

`include "generated_defines.svh"
`include "slot_defines.svh"

module chip_top_tb_wrap (
    `ifdef USE_POWER_PINS
    input  wire VDD,
    input  wire VSS,
    `endif

    input  wire clk_PAD,
    input  wire rst_n_PAD,

    input  wire [`NUM_INPUT_PADS-1:0] input_PAD_drv,
    input  wire [`NUM_INPUT_PADS-1:0] input_PAD_oe,
    output wire [`NUM_INPUT_PADS-1:0] input_PAD_mon,

    input  wire [`NUM_BIDIR_PADS-1:0] bidir_PAD_drv,
    input  wire [`NUM_BIDIR_PADS-1:0] bidir_PAD_oe,
    output wire [`NUM_BIDIR_PADS-1:0] bidir_PAD_mon
);

    wire [`NUM_INPUT_PADS-1:0]  input_PAD_net;
    wire [`NUM_BIDIR_PADS-1:0]  bidir_PAD_net;
    wire [`NUM_ANALOG_PADS-1:0] analog_PAD_net;
    `ifdef SLOT_1X1
    wire [`NUM_HV_PADS-1:0]     hv_PAD_net;
    `endif

    genvar gi;
    generate
        for (gi = 0; gi < `NUM_INPUT_PADS; gi = gi + 1) begin : gen_in_drv
            assign input_PAD_net[gi] = input_PAD_oe[gi] ? input_PAD_drv[gi] : 1'bz;
        end
        for (gi = 0; gi < `NUM_BIDIR_PADS; gi = gi + 1) begin : gen_bi_drv
            assign bidir_PAD_net[gi] = bidir_PAD_oe[gi] ? bidir_PAD_drv[gi] : 1'bz;
        end
    endgenerate

    assign input_PAD_mon = input_PAD_net;
    assign bidir_PAD_mon = bidir_PAD_net;

    `ifdef USE_POWER_PINS
    wire DVDD = VDD;
    wire DVSS = VSS;
    `endif

    chip_top i_chip_top (
        `ifdef USE_POWER_PINS
        .VDD        (VDD),
        .VSS        (VSS),
        .DVDD       (DVDD),
        .DVSS       (DVSS),
        `endif
        .clk_PAD    (clk_PAD),
        .rst_n_PAD  (rst_n_PAD),
        .input_PAD  (input_PAD_net),
        .bidir_PAD  (bidir_PAD_net),
        .analog_PAD (analog_PAD_net)
        `ifdef SLOT_1X1
        , .hv_PAD   (hv_PAD_net)
        `endif
    );

endmodule

`default_nettype wire

// SPDX-License-Identifier: Apache-2.0
//
// cryo_char_ctrl & cryo_selector: 1,024-address characterization switch matrix
// decoder and 8-channel /1024 ring-oscillator readout controller for `cryo_char_block` v1.
//
// Key silicon invariants:
//   1. `CUT_PATHS` defaults to the 306-code v1 freeze mask (`1..152`, `249..400`, `454`, `455`).
//   2. A DUT switch conducts only at the intersection `bank_enable[addr[9:4]] & member_enable[addr[3:0]]`,
//      with complementary PMOS gate controls `bank_enable_b = ~bank_enable` and
//      `member_enable_b = ~member_enable`. At most ONE `(bank, member)` intersection is active
//      across all 1,024 10-bit addresses, and any address change forces an all-open
//      break-before-make blank cycle before closing the new selection.
//   3. All 306 cut codes and all 638 unpopulated/unreplicated codes (944 codes total)
//      hold `ready == 0`, `bank_enable == 0`, `member_enable == 0`, and `ring_enable == 0`.
//   4. Decision 0005 oscillator receiver-mode select: `ro_read_b = ~ro_read` drives
//      complementary isolated-current (`ro_read = 0`) vs divided-frequency (`ro_read = 1`)
//      mode controls independently of switch-bank mutual exclusion.

`default_nettype none

module cryo_selector #(
    parameter [1023:0] CUT_PATHS = {
        256'h0000000000000000000000000000000000000000000000000000000000000000,
        256'h0000000000000000000000000000000000000000000000000000000000000000,
        256'h00000000000000c0000000000001ffffffffffffffffffffffffffffffffffff,
        256'hfe000000000000000000000001fffffffffffffffffffffffffffffffffffffe
    }
) (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        meas_en,
    input  wire [9:0]  addr,
    input  wire        ro_en,
    output wire        ready,
    output reg  [63:0] bank_enable,
    output reg  [15:0] member_enable,
    output wire [63:0] bank_enable_b,
    output wire [15:0] member_enable_b,
    output wire [7:0]  ring_enable
);
    reg [9:0] pending_addr;
    reg       sampled;
    reg [7:0] selected_ring;

    wire [8:0] code    = pending_addr[8:0];
    wire       replica = pending_addr[9];
    wire       enabled = rst_n && meas_en;

    wire primary = (code >= 9'd1   && code <= 9'd152) ||
                   (code >= 9'd249 && code <= 9'd418) ||
                   (code >= 9'd421 && code <= 9'd429) ||
                   (code >= 9'd436 && code <= 9'd446) ||
                   (code >= 9'd450 && code <= 9'd463) ||
                   (code >= 9'd465 && code <= 9'd468) ||
                   (code >= 9'd471 && code <= 9'd474) ||
                   (code >= 9'd478 && code <= 9'd484) || (code == 9'd487) ||
                   (code == 9'd510) || (code == 9'd511);
    wire [3:0] ring        = {code == 9'd487, code == 9'd484, code == 9'd483, code == 9'd482};
    wire       has_replica = (code >= 9'd456 && code <= 9'd463) || (|ring);
    wire       supported   = primary && (!replica || has_replica) && !CUT_PATHS[pending_addr];

    assign ready           = |bank_enable;
    assign ring_enable     = selected_ring & {8{ro_en}};
    assign bank_enable_b   = ~bank_enable;
    assign member_enable_b = ~member_enable;

    always @(posedge clk or negedge enabled) begin
        if (!enabled) begin
            pending_addr  <= 10'd0;
            sampled       <= 1'b0;
            bank_enable   <= 64'd0;
            member_enable <= 16'd0;
            selected_ring <= 8'd0;
        end else begin
            pending_addr <= addr;
            sampled      <= 1'b1;
            if (sampled && (addr == pending_addr) && supported) begin
                bank_enable   <= 64'd1 << pending_addr[9:4];
                member_enable <= 16'd1 << pending_addr[3:0];
                selected_ring <= replica ? {ring, 4'b0} : {4'b0, ring};
            end else begin
                bank_enable   <= 64'd0;
                member_enable <= 16'd0;
                selected_ring <= 8'd0;
            end
        end
    end
endmodule

module cryo_char_ctrl (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        meas_en,
    input  wire        ro_en,
    input  wire        ro_read,
    input  wire [9:0]  addr,
    input  wire [7:0]  ro_clk,
    output wire        ready,
    output wire        ro_out,
    output wire        ro_read_b,
    output wire [63:0] bank_enable,
    output wire [15:0] member_enable,
    output wire [63:0] bank_enable_b,
    output wire [15:0] member_enable_b,
    output wire [7:0]  ring_enable
);
    assign ro_read_b = ~ro_read;

    cryo_selector select_path (
        .clk             (clk),
        .rst_n           (rst_n),
        .meas_en         (meas_en),
        .addr            (addr),
        .ro_en           (ro_en),
        .ready           (ready),
        .bank_enable     (bank_enable),
        .member_enable   (member_enable),
        .bank_enable_b   (bank_enable_b),
        .member_enable_b (member_enable_b),
        .ring_enable     (ring_enable)
    );

    wire [7:0] divided;
    genvar i;
    generate
        for (i = 0; i < 8; i = i + 1) begin : ring
            (* async_reg = "true" *) reg [1:0] armed;
            always @(posedge ro_clk[i] or negedge ring_enable[i]) begin
                if (!ring_enable[i])
                    armed <= 2'b00;
                else
                    armed <= {armed[0], 1'b1};
            end

            reg [9:0] count;
            always @(posedge ro_clk[i] or negedge armed[1]) begin
                if (!armed[1])
                    count <= 10'd0;
                else
                    count <= count + 10'd1;
            end
            assign divided[i] = count[9] & ring_enable[i];
        end
    endgenerate

    assign ro_out = |divided;
endmodule

`default_nettype wire

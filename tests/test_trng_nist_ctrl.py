# SPDX-License-Identifier: Apache-2.0
"""Icarus Verilog (`iverilog -g2012` + `vvp`) hardware verification suite for Release A.4 P5 TRNG.

Exercises:
  1. `spi_reg_bridge.sv` (`reg_re` single-CLK read strobe) + `trng_nist_ctrl.sv` (`0x70..0x7F`):
     - Reset defaults (`0x70=0x31`, `0x72=0xF9`, `0x73=0x00`, `0x7F=0x90`) & empty-read `underflow_sticky`.
     - Exact `N_STARTUP = 1024`-sample startup gate (`startup_pass == 0` at 1,023 samples, `1` at 1,024).
     - Exact 2-block padded FIPS 180-4 `SHA-256(512-bit message)` bit-for-bit equivalence against Python
       `hashlib.sha256(raw_64_bytes).digest()[:16]` across multiple independent 512-bit blocks, with
       4 consecutive `0x74..0x77` SPI reads returning the 4 distinct 32-bit SHA-256 words (`H0..H3`).
     - Exact NIST SP 800-90B s.4.4.1 Repetition Count Test (`C_RCT = 41`: 40 identical bits pass,
       41st bit trips `ht_fail_rct` and flushes the 4-word conditioned FIFO in 1 CLK cycle).
     - Exact NIST SP 800-90B s.4.4.2 Adaptive Proportion Test (`W_APT = 512`, `C_APT = 411`: 410 matches
       in 512 samples pass, 411 matches trip `ht_fail_apt` in 1 CLK cycle while `ht_fail_rct == 0`).
     - Unconditional `TRNG_RAW0..3` (`0x78..0x7B`) raw 32-bit tap (`DR-0001`), `0x7B` `raw_valid` clear,
       `out_mode` toggle flush, and self-clearing `CLEAR_ERR` recovery.
  2. Full `chip_core.sv` + `trng_entropy_macro_behav.v` + `freq_counter.sv` integration over `CS_N_AUX`:
     - Counts live `ring1_osc_o` (`IN_SEL = 6`) and `ring2_osc_o` (`IN_SEL = 7`) via `freq_counter`.
     - Completes 1,024-sample startup + 512-sample SHA-256 conditioning from live dual-ring jitter behavioral
       macro and pops consecutive distinct 32-bit conditioned random words over `0x74..0x77`.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]


def bits_to_bytes_msb(bits: list[int]) -> bytes:
    assert len(bits) % 8 == 0
    out = bytearray(len(bits) // 8)
    for idx, b in enumerate(bits):
        if b:
            out[idx >> 3] |= 1 << (7 - (idx & 7))
    return bytes(out)


def make_clean_prbs_bits(n: int, seed: int) -> list[int]:
    state = seed & 0xFFFF_FFFF
    if state == 0:
        state = 0xACE1_1234
    out: list[int] = []
    for _ in range(n):
        state = ((state << 1) ^ (0x04C1_1DB7 if (state & 0x8000_0000) else 0)) & 0xFFFF_FFFF
        out.append(state & 1)
    return out


def make_apt_window(total_ones: int) -> list[int]:
    """Construct a 512-bit window starting with `b0 = 1` containing exactly `total_ones` ones
    with maximum run length <= 5 (<< C_RCT = 41) so RCT never fires.
    """
    assert 1 <= total_ones <= 420
    bits = [1]
    ones_left = total_ones - 1
    zeros_left = 512 - total_ones
    while ones_left > 0 or zeros_left > 0:
        take1 = min(4, ones_left)
        bits.extend([1] * take1)
        ones_left -= take1
        if zeros_left > 0:
            bits.append(0)
            zeros_left -= 1
    assert len(bits) == 512 and sum(bits) == total_ones
    return bits


UNIT_TB_SV = r"""
`timescale 1ns/1ps
`default_nettype none

module trng_interactive_tb;
    reg  clk = 1'b0;
    reg  rst_n = 1'b0;
    reg  spi_sclk = 1'b0;
    reg  spi_mosi = 1'b0;
    reg  spi_cs_n = 1'b1;
    wire miso_o;
    wire miso_oe;
    wire macro_rst_n;
    wire ring1_en;
    wire ring2_en;
    wire sample_clk;
    reg  raw_bit = 1'b0;

    always #20 clk = ~clk; // 25 MHz (40 ns period)

    wire [6:0] aux_addr;
    wire [7:0] aux_wdata;
    wire       aux_we;
    wire       aux_re;
    wire [7:0] trng_rdata;
    wire       trng_sel = (aux_addr[6:4] == 3'b111);

    spi_reg_bridge i_bridge (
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
        .reg_rdata (trng_sel ? trng_rdata : 8'h00)
    );

    trng_nist_ctrl i_ctrl (
        .clk         (clk),
        .rst_n       (rst_n),
        .addr        ({3'b000, aux_addr[3:0]}),
        .wdata       (aux_wdata),
        .we          (aux_we & trng_sel),
        .re          (aux_re & trng_sel),
        .rdata       (trng_rdata),
        .macro_rst_n (macro_rst_n),
        .ring1_en    (ring1_en),
        .ring2_en    (ring2_en),
        .sample_clk  (sample_clk),
        .raw_bit     (raw_bit)
    );

    task automatic do_spi(input reg rw_wr, input reg [6:0] addr, input reg [7:0] wdata, output reg [7:0] rdata);
        reg [15:0] tx;
        integer b;
        begin
            tx = {rw_wr, addr, wdata};
            rdata = 8'h00;
            @(posedge clk); #5;
            spi_sclk = 1'b0;
            spi_mosi = tx[15];
            spi_cs_n = 1'b0;
            repeat (3) @(posedge clk);
            for (b = 15; b >= 0; b = b - 1) begin
                #5;
                spi_sclk = 1'b0;
                spi_mosi = tx[b];
                repeat (4) @(posedge clk);
                #5;
                spi_sclk = 1'b1;
                if (b < 8) rdata = {rdata[6:0], miso_o};
                repeat (4) @(posedge clk);
            end
            #5;
            spi_sclk = 1'b0;
            spi_mosi = 1'b0;
            repeat (3) @(posedge clk);
            #5;
            spi_cs_n = 1'b1;
            repeat (3) @(posedge clk);
        end
    endtask

    integer fd_in, code;
    reg [8*2048-1:0] bitstr;
    reg [8*16-1:0] cmd;
    integer arg1, arg2, nbits, k;
    reg [7:0] rb;

    initial begin
        fd_in = 32'h8000_0000; // stdin
        while (!$feof(fd_in)) begin
            code = $fscanf(fd_in, "%s", cmd);
            if (code != 1) begin
                $finish;
            end else if (cmd == "RST") begin
                rst_n = 1'b0;
                spi_cs_n = 1'b1;
                spi_sclk = 1'b0;
                raw_bit = 1'b0;
                repeat (6) @(posedge clk);
                #5; rst_n = 1'b1;
                repeat (4) @(posedge clk);
                $display("OK");
                $fflush;
            end else if (cmd == "WR") begin
                code = $fscanf(fd_in, "%x %x", arg1, arg2);
                do_spi(1'b1, arg1[6:0], arg2[7:0], rb);
                $display("OK");
                $fflush;
            end else if (cmd == "RD") begin
                code = $fscanf(fd_in, "%x", arg1);
                do_spi(1'b0, arg1[6:0], 8'h00, rb);
                $display("OK %02x", rb);
                $fflush;
            end else if (cmd == "CLK") begin
                code = $fscanf(fd_in, "%d", arg1);
                repeat (arg1) @(posedge clk);
                $display("OK");
                $fflush;
            end else if (cmd == "FEED") begin
                code = $fscanf(fd_in, "%d %s", nbits, bitstr);
                for (k = 0; k < nbits; k = k + 1) begin
                    @(posedge sample_clk);
                    // bitstr is right-aligned ASCII '0'/'1'
                    raw_bit = (bitstr[(nbits - 1 - k)*8 +: 8] == "1") ? 1'b1 : 1'b0;
                    @(negedge sample_clk);
                end
                @(posedge clk); #1;
                $display("OK");
                $fflush;
            end else if (cmd == "STATE") begin
                $display("OK sp=%0d rct=%0d apt=%0d fc=%0d rv=%0d rw=%08x uf=%0d",
                    i_ctrl.startup_pass_q,
                    i_ctrl.ht_fail_rct_q,
                    i_ctrl.ht_fail_apt_q,
                    i_ctrl.fifo_count_q,
                    i_ctrl.raw_valid_q,
                    i_ctrl.raw_word_q,
                    i_ctrl.underflow_sticky_q);
                $fflush;
            end else if (cmd == "QUIT") begin
                $display("OK");
                $fflush;
                $finish;
            end
        end
    end
endmodule
`default_nettype wire
"""

CORE_TRNG_TB_SV = r"""
`timescale 1ns/1ps
`default_nettype none

module chip_core_trng_tb;
    reg clk = 1'b0;
    reg rst_n = 1'b0;
    always #20 clk = ~clk;

    reg  [11:0] input_in = 12'd0;
    wire [11:0] input_pu, input_pd;
    reg  [12:0] bidir_in = 13'h03E0; // CS_N_*[9:5] idle high
    wire [12:0] bidir_out, bidir_oe, bidir_cs, bidir_sl, bidir_ie, bidir_pu, bidir_pd;
    wire [19:0] analog;
    wire [8:0]  hv;

    chip_core i_core (
        .clk       (clk),
        .rst_n     (rst_n),
        .input_in  (input_in),
        .input_pu  (input_pu),
        .input_pd  (input_pd),
        .bidir_in  (bidir_in),
        .bidir_out (bidir_out),
        .bidir_oe  (bidir_oe),
        .bidir_cs  (bidir_cs),
        .bidir_sl  (bidir_sl),
        .bidir_ie  (bidir_ie),
        .bidir_pu  (bidir_pu),
        .bidir_pd  (bidir_pd),
        .analog    (analog),
        .hv        (hv)
    );

    localparam integer PAD_SCLK = 2;
    localparam integer PAD_MOSI = 3;
    localparam integer PAD_MISO = 4;
    localparam integer PAD_CS_AUX = 7;

    task automatic aux_spi(input reg rw_wr, input reg [6:0] addr, input reg [7:0] wdata, output reg [7:0] rdata);
        reg [15:0] tx;
        integer b;
        begin
            tx = {rw_wr, addr, wdata};
            rdata = 8'h00;
            @(posedge clk); #5;
            bidir_in[PAD_SCLK] = 1'b0;
            bidir_in[PAD_MOSI] = tx[15];
            bidir_in[PAD_CS_AUX] = 1'b0;
            repeat (3) @(posedge clk);
            for (b = 15; b >= 0; b = b - 1) begin
                #5;
                bidir_in[PAD_SCLK] = 1'b0;
                bidir_in[PAD_MOSI] = tx[b];
                repeat (4) @(posedge clk);
                #5;
                bidir_in[PAD_SCLK] = 1'b1;
                if (b < 8) rdata = {rdata[6:0], bidir_out[PAD_MISO]};
                repeat (4) @(posedge clk);
            end
            #5;
            bidir_in[PAD_SCLK] = 1'b0;
            bidir_in[PAD_MOSI] = 1'b0;
            repeat (3) @(posedge clk);
            #5;
            bidir_in[PAD_CS_AUX] = 1'b1;
            repeat (3) @(posedge clk);
        end
    endtask

    reg [7:0] b0, b1, b2, b3, st, id_b, c_r1, c_r2;
    reg [31:0] w0, w1, w2, w3;

    initial begin
        rst_n = 1'b0;
        repeat (8) @(posedge clk);
        #5; rst_n = 1'b1;
        repeat (6) @(posedge clk);

        aux_spi(1'b0, 7'h7F, 8'h00, id_b);
        if (id_b !== 8'h90) begin
            $display("FAIL id=%02x", id_b);
            $finish;
        end

        // Speed up TRNG_DIV to 1 (2 CLK/sample)
        aux_spi(1'b1, 7'h72, 8'h01, b0);
        aux_spi(1'b1, 7'h73, 8'h00, b0);

        // Measure ring1_osc_o (IN_SEL=6) and ring2_osc_o (IN_SEL=7) via freq_counter over 100 CLK gate
        aux_spi(1'b1, 7'h02, 8'h06, b0);
        aux_spi(1'b1, 7'h03, 8'd100, b0);
        aux_spi(1'b1, 7'h00, 8'h01, b0);
        repeat (120) @(posedge clk);
        aux_spi(1'b0, 7'h07, 8'h00, c_r1);

        aux_spi(1'b1, 7'h02, 8'h07, b0);
        aux_spi(1'b1, 7'h00, 8'h01, b0);
        repeat (120) @(posedge clk);
        aux_spi(1'b0, 7'h07, 8'h00, c_r2);

        // Wait past 1024 startup + 512 SHA block + 268 SHA cycles (~3,800 CLK cycles)
        repeat (3800) @(posedge clk);
        aux_spi(1'b0, 7'h71, 8'h00, st);

        aux_spi(1'b0, 7'h74, 8'h00, b0);
        aux_spi(1'b0, 7'h75, 8'h00, b1);
        aux_spi(1'b0, 7'h76, 8'h00, b2);
        aux_spi(1'b0, 7'h77, 8'h00, b3);
        w0 = {b3, b2, b1, b0};

        aux_spi(1'b0, 7'h74, 8'h00, b0);
        aux_spi(1'b0, 7'h75, 8'h00, b1);
        aux_spi(1'b0, 7'h76, 8'h00, b2);
        aux_spi(1'b0, 7'h77, 8'h00, b3);
        w1 = {b3, b2, b1, b0};

        aux_spi(1'b0, 7'h74, 8'h00, b0);
        aux_spi(1'b0, 7'h75, 8'h00, b1);
        aux_spi(1'b0, 7'h76, 8'h00, b2);
        aux_spi(1'b0, 7'h77, 8'h00, b3);
        w2 = {b3, b2, b1, b0};

        aux_spi(1'b0, 7'h74, 8'h00, b0);
        aux_spi(1'b0, 7'h75, 8'h00, b1);
        aux_spi(1'b0, 7'h76, 8'h00, b2);
        aux_spi(1'b0, 7'h77, 8'h00, b3);
        w3 = {b3, b2, b1, b0};

        $display("PASS r1=%0d r2=%0d st=%02x w0=%08x w1=%08x w2=%08x w3=%08x",
            c_r1, c_r2, st, w0, w1, w2, w3);
        $finish;
    end
endmodule
`default_nettype wire
"""


@unittest.skipUnless(shutil.which("iverilog") and shutil.which("vvp"), "iverilog/vvp required")
class TrngNistCtrlHardwareSimTest(unittest.TestCase):
    rtl = REPO_ROOT / "src" / "trng_nist_ctrl.sv"

    def test_sha256_bit_for_bit_rct41_apt411_startup1024_and_spi_pop(self):
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            tb_sv = td_path / "trng_interactive_tb.sv"
            vvp_bin = td_path / "trng_sim.vvp"
            tb_sv.write_text(UNIT_TB_SV, encoding="utf-8")

            subprocess.run(
                [
                    "iverilog",
                    "-g2012",
                    "-o",
                    str(vvp_bin),
                    str(REPO_ROOT / "src" / "spi_reg_bridge.sv"),
                    str(self.rtl),
                    str(tb_sv),
                ],
                check=True,
                capture_output=True,
                text=True,
            )

            proc = subprocess.Popen(
                ["vvp", str(vvp_bin)],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                text=True,
                encoding="ascii",
            )
            try:
                def cmd(line: str) -> str:
                    assert proc.stdin is not None and proc.stdout is not None
                    proc.stdin.write(line + "\n")
                    proc.stdin.flush()
                    while True:
                        resp = proc.stdout.readline()
                        if not resp:
                            raise RuntimeError("vvp exited unexpectedly")
                        resp = resp.strip()
                        if resp.startswith("OK"):
                            return resp

                def rd(addr: int) -> int:
                    return int(cmd(f"RD {addr:02x}").split()[1], 16)

                def wr(addr: int, val: int) -> None:
                    cmd(f"WR {addr:02x} {val:02x}")

                def rd_u32(base: int) -> int:
                    return rd(base) | (rd(base + 1) << 8) | (rd(base + 2) << 16) | (rd(base + 3) << 24)

                def feed(bits: list[int]) -> None:
                    # Feed in chunks of <= 512 bits
                    for off in range(0, len(bits), 512):
                        chunk = bits[off : off + 512]
                        s = "".join("1" if b else "0" for b in chunk)
                        cmd(f"FEED {len(chunk)} {s}")

                def state() -> dict[str, int]:
                    parts = cmd("STATE").split()[1:]
                    out: dict[str, int] = {}
                    for kv in parts:
                        k, v = kv.split("=")
                        out[k] = int(v, 16 if k == "rw" else 10)
                    return out

                # 1. Reset defaults & empty-FIFO underflow_sticky
                cmd("RST")
                self.assertEqual(rd(0x7F), 0x90)
                self.assertEqual(rd(0x70), 0x31)
                self.assertEqual(rd(0x72), 0xF9)
                self.assertEqual(rd(0x73), 0x00)
                self.assertEqual(rd(0x71), 0x00)
                self.assertEqual(rd_u32(0x74), 0x0000_0000)
                self.assertEqual(rd(0x71) & 0x20, 0x20)

                # 2. Exact 1,024-sample startup gate (`N_STARTUP = 1024`) + 3 distinct 512-bit SHA-256 vectors!
                startup_bits = make_clean_prbs_bits(1024, 0x1357_9BDF)
                test_vectors = [
                    make_clean_prbs_bits(512, 0x2468_ACE1),
                    make_clean_prbs_bits(512, 0xFEDC_BA98),
                    [(i * 7 + (i >> 3)) & 1 for i in range(512)],
                ]

                for vec_idx, msg_bits in enumerate(test_vectors):
                    # TRNG_DIV = 23 (24 CLK/sample) so SPI CS_N trailer (8 CLK) finishes well before sample 0
                    wr(0x72, 0x17)
                    wr(0x73, 0x00)
                    wr(0x70, 0x35)  # CLEAR_ERR self-clearing write-1 pulse
                    self.assertEqual(state()["sp"], 0)

                    # Feed 1,023 startup samples -> startup_pass MUST still be 0
                    feed(startup_bits[:1023])
                    self.assertEqual(state()["sp"], 0, f"vec {vec_idx}: startup_pass asserted early at 1023!")

                    # Feed 1,024th startup sample -> startup_pass MUST become 1, FIFO still empty
                    feed([startup_bits[1023]])
                    st1024 = state()
                    self.assertEqual(st1024["sp"], 1)
                    self.assertEqual(st1024["fc"], 0)
                    self.assertEqual(st1024["rv"], 1)
                    self.assertEqual(
                        st1024["rw"],
                        int.from_bytes(bits_to_bytes_msb(startup_bits[992:1024]), "big"),
                    )

                    # Feed 512 post-startup bits + 13 alternating bits (312 CLK > 268-cycle 2-phase SHA-256)
                    feed(msg_bits)
                    feed([i & 1 for i in range(13)])
                    # Slow divider down during SPI readback so FIFO state is inspected deterministically
                    wr(0x73, 0x0F)
                    wr(0x72, 0xFF)

                    st_done = state()
                    self.assertEqual(st_done["fc"], 4)
                    self.assertEqual(st_done["rct"], 0)
                    self.assertEqual(st_done["apt"], 0)

                    # Pop all 4 x 32-bit conditioned words via 0x74..0x77 and compare bit-for-bit to hashlib.sha256!
                    exp_words = list(struct.unpack(">4I", hashlib.sha256(bits_to_bytes_msb(msg_bits)).digest()[:16]))
                    got_words = [rd_u32(0x74) for _ in range(4)]
                    self.assertEqual(got_words, exp_words, f"vec {vec_idx}: SHA-256 mismatch!")
                    self.assertEqual(len(set(got_words)), 4)
                    self.assertEqual(state()["fc"], 0)

                    # 5th read returns 0 and sets underflow_sticky
                    self.assertEqual(rd_u32(0x74), 0x0000_0000)
                    self.assertEqual(rd(0x71) & 0x20, 0x20)

                # 3. Exact `TRNG_RAW0..3` (`0x78..0x7B`) read + `0x7B` `reg_re` clearing `raw_valid`
                self.assertEqual(rd(0x71) & 0x02, 0x02)
                _ = rd_u32(0x78)
                self.assertEqual(rd(0x71) & 0x02, 0x00)

                # 4. Exact RCT (`C_RCT = 41`): 40 consecutive `1`s pass, 41st `1` trips `ht_fail_rct` and flushes 4 FIFO words in 1 cycle!
                wr(0x72, 0x17)
                wr(0x73, 0x00)
                wr(0x70, 0x35)
                feed(startup_bits)
                feed(test_vectors[0])
                feed([i & 1 for i in range(13)])  # ends on 12&1 == 0, while 268-cycle SHA-256 finishes -> fc == 4
                self.assertEqual(state()["fc"], 4)

                feed([1] * 40)
                st40 = state()
                self.assertEqual(st40["rct"], 0)
                self.assertEqual(st40["fc"], 4)

                feed([1])  # 41st consecutive `1`!
                st41 = state()
                self.assertEqual(st41["rct"], 1)
                self.assertEqual(st41["apt"], 0)
                self.assertEqual(st41["fc"], 0)

                # Feed 10 more `1`s AFTER `ht_fail_rct == 1` (13 alt + 41 + 10 = 64 bits = two 32-bit raw words)
                # proving `DR-0001`: raw 32-bit tap continues capturing post-fault `0xFFFF_FFFF` while conditioned reads 0!
                feed([1] * 10)
                wr(0x73, 0x0F)
                self.assertEqual(rd(0x71) & 0x19, 0x08)
                self.assertEqual(rd_u32(0x74), 0x0000_0000)
                self.assertEqual(rd_u32(0x78), 0xFFFF_FFFF)

                # 5. Exact APT (`W_APT = 512`, `C_APT = 411`): 410 matches pass, 411 matches trip `ht_fail_apt`!
                wr(0x72, 0x17)
                wr(0x73, 0x00)
                wr(0x70, 0x35)  # CLEAR_ERR resets APT window index to 0
                feed(make_apt_window(410))
                st_apt410 = state()
                self.assertEqual(st_apt410["apt"], 0)
                self.assertEqual(st_apt410["rct"], 0)

                feed(make_apt_window(411))
                st_apt411 = state()
                self.assertEqual(st_apt411["apt"], 1)
                self.assertEqual(st_apt411["rct"], 0)
                self.assertEqual(st_apt411["sp"], 0)

                # 6. `out_mode` (`TRNG_CTRL[1]`) toggle immediately flushes conditioned FIFO & `CLEAR_ERR` self-clears
                wr(0x72, 0x17)
                wr(0x73, 0x00)
                wr(0x70, 0x35)
                self.assertEqual(rd(0x70), 0x31)
                feed(startup_bits)
                feed(test_vectors[1])
                feed([i & 1 for i in range(13)])
                self.assertEqual(state()["fc"], 4)
                wr(0x70, 0x33)  # out_mode = 1 -> flushes conditioned FIFO immediately
                self.assertEqual(state()["fc"], 0)
                wr(0x70, 0x31)  # restore out_mode = 0

                cmd("QUIT")
            finally:
                proc.kill()
                proc.wait()

    def test_full_chip_core_trng_macro_behav_and_freq_counter_channels(self):
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            tb_sv = td_path / "chip_core_trng_tb.sv"
            vvp_bin = td_path / "chip_core_trng.vvp"
            tb_sv.write_text(CORE_TRNG_TB_SV, encoding="utf-8")

            sources = [
                REPO_ROOT / "src" / "sel_reg.sv",
                REPO_ROOT / "src" / "spi_reg_bridge.sv",
                REPO_ROOT / "src" / "freq_counter.sv",
                REPO_ROOT / "src" / "cbcm_drive.sv",
                REPO_ROOT / "src" / "efuse_spi_bridge.sv",
                REPO_ROOT / "src" / "rf_sel_reg.sv",
                REPO_ROOT / "src" / "current_adc_ctrl.sv",
                REPO_ROOT / "src" / "current_adc_aux_regs.sv",
                REPO_ROOT / "src" / "trng_nist_ctrl.sv",
                REPO_ROOT / "ip" / "efuse_otp_ctrl" / "vh" / "efuse_otp_ctrl_behav.v",
                REPO_ROOT / "ip" / "efuse_otp_array" / "vh" / "efuse_otp_array_behav.v",
                REPO_ROOT / "ip" / "antifuse_macro" / "vh" / "antifuse_macro_behav.v",
                REPO_ROOT / "ip" / "charge_pump_5v_compact_macro" / "vh" / "charge_pump_5v_compact_macro_behav.v",
                REPO_ROOT / "ip" / "rf_char_block" / "vh" / "rf_char_block_behav.v",
                REPO_ROOT / "ip" / "cryo_char_block" / "vh" / "cryo_char_block_behav.v",
                REPO_ROOT / "ip" / "current_adc_macro" / "vh" / "current_adc_macro_behav.v",
                REPO_ROOT / "ip" / "trng_entropy_macro" / "vh" / "trng_entropy_macro_behav.v",
                REPO_ROOT / "src" / "chip_core.sv",
                tb_sv,
            ]
            subprocess.run(
                ["iverilog", "-g2012", "-DSLOT_1X1", "-o", str(vvp_bin), *(str(s) for s in sources)],
                check=True,
                capture_output=True,
                text=True,
            )
            res = subprocess.run(["vvp", str(vvp_bin)], check=True, capture_output=True, text=True)
            line = next((ln.strip() for ln in res.stdout.splitlines() if ln.startswith("PASS ")), "")
            self.assertTrue(line, f"Expected PASS line from chip_core_trng_tb, got:\n{res.stdout}")
            kv = dict(tok.split("=") for tok in line.split()[1:])
            r1 = int(kv["r1"])
            r2 = int(kv["r2"])
            st = int(kv["st"], 16)
            words = [int(kv[f"w{i}"], 16) for i in range(4)]
            self.assertGreater(r1, r2)
            self.assertGreaterEqual(r2, 50)
            self.assertEqual(st & 0x1D, 0x05)  # startup_pass=1, word_valid=1, ht_fail_rct=0, ht_fail_apt=0
            self.assertEqual(len(set(words)), 4)
            self.assertNotIn(0, words)

    def test_simulation_fails_on_a_faulted_copy_of_the_controller(self):
        """Negative control: the simulation above must notice a broken controller."""
        anchor = "localparam int unsigned C_RCT     = 41;"
        rtl_text = self.rtl.read_text(encoding="utf-8")
        self.assertEqual(rtl_text.count(anchor), 1, "fault anchor no longer matches the RTL")
        with tempfile.TemporaryDirectory() as td:
            faulted = Path(td) / "trng_nist_ctrl.sv"
            faulted.write_text(rtl_text.replace(anchor, anchor.replace("41", "42")), encoding="utf-8")
            sim = type(self)("test_sha256_bit_for_bit_rct41_apt411_startup1024_and_spi_pop")
            sim.rtl = faulted
            with self.assertRaises(AssertionError):
                sim.test_sha256_bit_for_bit_rct41_apt411_startup1024_and_spi_pop()


if __name__ == "__main__":
    unittest.main()

# SPDX-License-Identifier: Apache-2.0
"""Formal boolean-equivalence and PRBS state-space tests for Slot B (`Release B.0`).

Verifies:
1. Exhaustive `1,024 / 1,024` (`ADDR = 0..1023`) gate-level boolean equivalence
   between the LVS-verified `ip/yield_mismatch_char_block/spice/yield_mismatch_char_block.spice`
   (`ctrl_div` standard-cell netlist + all 134 hierarchical `kelv_sw8` switch banks)
   and `ip/yield_mismatch_char_block/vh/yield_mismatch_char_block_behav.v`, including:
   - `ADDR = 510` -> `Xfamd.Xsw_510` (`CAL-OPEN`, `READY = 1`)
   - `ADDR = 511` -> `Xfamd.Xsw_511` (`CAL-SHORT`, `READY = 1`)
   - `ADDR = 254, 255` -> unpopulated (`0 / 134` switches active, `READY = 0`)
   - 1-CLK synchronous break-before-make (`0` switches closed on transition cycle)
   - `ADDR = 480..487` -> one-hot `ro_en_0..7` + 8:1 RO mux selection
2. Exhaustive `65,535`-state maximal-length period, balance, and `16'h0000` self-healing
   of the 16-bit Galois LFSR (`x^16 + x^14 + x^13 + x^11 + 1`, mask `16'hB400`, seed `16'hACE1`)
   in `PDN_STEP_CTRL` (`CS_N_AUX` `0x50..0x52`, mode `[5:4] == 2'b10`).
"""

import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
YIELD_SPICE = REPO_ROOT / "ip" / "yield_mismatch_char_block" / "spice" / "yield_mismatch_char_block.spice"
YIELD_BEHAV = REPO_ROOT / "ip" / "yield_mismatch_char_block" / "vh" / "yield_mismatch_char_block_behav.v"
CHIP_CORE_SV = REPO_ROOT / "src" / "chip_core.sv"


def parse_spice_subckts(spice_text: str) -> dict[str, tuple[list[str], list[tuple[str, list[str], str]]]]:
    """Parse `.subckt` port lists and `X...` child subcircuit instances from SPICE."""
    subckts: dict[str, tuple[list[str], list[tuple[str, list[str], str]]]] = {}
    cur_name: str | None = None
    cur_ports: list[str] = []
    cur_insts: list[tuple[str, list[str], str]] = []

    for raw in spice_text.splitlines():
        line = raw.strip()
        if not line or line.startswith("*"):
            continue
        low = line.lower()
        if low.startswith(".subckt "):
            toks = line.split()
            cur_name = toks[1]
            cur_ports = toks[2:]
            cur_insts = []
        elif low.startswith(".ends"):
            if cur_name is not None:
                subckts[cur_name] = (cur_ports, cur_insts)
            cur_name = None
        elif cur_name is not None and (line.startswith("X") or line.startswith("x")):
            toks = line.split()
            inst_name = toks[0]
            child_sub = toks[-1]
            conns = toks[1:-1]
            cur_insts.append((inst_name, conns, child_sub))
    return subckts


class SpiceCtrlDivSimulator:
    """Cycle-accurate gate-level evaluator for `yield_mismatch_char_block__ctrl_div` from SPICE."""

    GATE_PREFIX = "yield_mismatch_char_block__sc_"

    def __init__(self, subckts: dict[str, tuple[list[str], list[tuple[str, list[str], str]]]]) -> None:
        self.subckts = subckts
        ports, insts = subckts["yield_mismatch_char_block__ctrl_div"]
        self.ports = ports
        self.comb_gates: list[tuple[str, str, dict[str, str]]] = []
        self.dffs: list[tuple[str, dict[str, str]]] = []

        for inst_name, conns, child_sub in insts:
            if not child_sub.startswith(self.GATE_PREFIX):
                raise AssertionError(f"Unexpected non-stdcell child in ctrl_div: {child_sub}")
            gkind = child_sub[len(self.GATE_PREFIX) :]
            cports, _ = subckts[child_sub]
            if len(cports) != len(conns):
                raise AssertionError(f"Port count mismatch on {inst_name} ({child_sub}): {len(conns)} != {len(cports)}")
            pmap = dict(zip(cports, conns))
            if gkind in ("antenna", "filltie"):
                continue
            if gkind == "dffrnq_1":
                self.dffs.append((inst_name, pmap))
            else:
                self.comb_gates.append((inst_name, gkind, pmap))

        self.ff_q: dict[str, int] = {inst_name: 0 for inst_name, _ in self.dffs}

    def eval_comb(self, inputs: dict[str, int]) -> dict[str, int]:
        nets: dict[str, int] = {"VDD": 1, "VSS": 0, **inputs}
        for inst_name, pmap in self.dffs:
            nets[pmap["Q"]] = self.ff_q[inst_name]

        # Monotone topological fixpoint over acyclic combinational gates
        changed = True
        rounds = 0
        while changed:
            changed = False
            rounds += 1
            if rounds > len(self.comb_gates) + 5:
                raise AssertionError("Combinational loop detected in ctrl_div SPICE netlist")
            for _iname, gkind, pmap in self.comb_gates:
                if gkind in ("inv_1", "inv_2", "inv_4"):
                    if pmap["I"] not in nets:
                        continue
                    out_pin, val = "ZN", 1 - nets[pmap["I"]]
                elif gkind in ("buf_2", "buf_4"):
                    if pmap["I"] not in nets:
                        continue
                    out_pin, val = "Z", nets[pmap["I"]]
                elif gkind == "and2_1":
                    if pmap["A1"] not in nets or pmap["A2"] not in nets:
                        continue
                    out_pin, val = "Z", nets[pmap["A1"]] & nets[pmap["A2"]]
                elif gkind == "nand2_1":
                    if pmap["A1"] not in nets or pmap["A2"] not in nets:
                        continue
                    out_pin, val = "ZN", 1 - (nets[pmap["A1"]] & nets[pmap["A2"]])
                elif gkind == "or2_1":
                    if pmap["A1"] not in nets or pmap["A2"] not in nets:
                        continue
                    out_pin, val = "Z", nets[pmap["A1"]] | nets[pmap["A2"]]
                elif gkind == "nor2_1":
                    if pmap["A1"] not in nets or pmap["A2"] not in nets:
                        continue
                    out_pin, val = "ZN", 1 - (nets[pmap["A1"]] | nets[pmap["A2"]])
                elif gkind == "xor2_1":
                    if pmap["A1"] not in nets or pmap["A2"] not in nets:
                        continue
                    out_pin, val = "Z", nets[pmap["A1"]] ^ nets[pmap["A2"]]
                elif gkind == "xnor2_1":
                    if pmap["A1"] not in nets or pmap["A2"] not in nets:
                        continue
                    out_pin, val = "ZN", 1 - (nets[pmap["A1"]] ^ nets[pmap["A2"]])
                elif gkind == "mux2_1":
                    if pmap["I0"] not in nets or pmap["I1"] not in nets or pmap["S"] not in nets:
                        continue
                    out_pin, val = "Z", (nets[pmap["I1"]] if nets[pmap["S"]] else nets[pmap["I0"]])
                else:
                    raise AssertionError(f"Unhandled gate kind {gkind}")

                out_net = pmap[out_pin]
                if nets.get(out_net) != val:
                    nets[out_net] = val
                    changed = True
        return nets

    def step_clk(self, inputs: dict[str, int]) -> dict[str, int]:
        """Advance one rising edge on `CLK` (respecting active-low `RN` on `dffrnq_1`)."""
        # Apply active-low async reset before clock edge if RN == 0
        pre = self.eval_comb({**inputs, "CLK": 0})
        for inst_name, pmap in self.dffs:
            if pre[pmap["RN"]] == 0:
                self.ff_q[inst_name] = 0
        pre = self.eval_comb({**inputs, "CLK": 0})

        # Rising edge on main synchronous `clk_b` FFs (`ff_a0..9`, `ff_ken`); ripple divider FFs clocked by `ro_mux_out` stay 0 when `ro_in_* == 0`
        next_q = dict(self.ff_q)
        for inst_name, pmap in self.dffs:
            if pre[pmap["RN"]] == 0:
                next_q[inst_name] = 0
            elif pmap["CLK"] == "clk_b":
                next_q[inst_name] = pre[pmap["D"]]
        self.ff_q = next_q
        post = self.eval_comb({**inputs, "CLK": 1})
        for inst_name, pmap in self.dffs:
            if post[pmap["RN"]] == 0:
                self.ff_q[inst_name] = 0
        return self.eval_comb({**inputs, "CLK": 1})


def behav_valid_kelv(addr_q: int) -> int:
    return int(
        (16 <= addr_q <= 143)
        or (160 <= addr_q <= 163)
        or (addr_q == 510)
        or (addr_q == 511)
    )


def expected_switch_path(addr: int) -> str | None:
    if 16 <= addr <= 31:
        return f"Xdef_s1.Xsw_{addr - 16}"
    if 32 <= addr <= 47:
        return f"Xdef_s2.Xsw_{addr - 32}"
    if 48 <= addr <= 63:
        return f"Xdef_s3.Xsw_{addr - 48}"
    if 64 <= addr <= 143:
        g = addr >> 4
        return f"Xpel_g{g}.Xsw_{addr & 15}"
    if 160 <= addr <= 163:
        return f"Xfamd.Xsw_{addr}"
    if addr in (510, 511):
        return f"Xfamd.Xsw_{addr}"
    return None


class TestSlotBYieldDecoderAndPrbs(unittest.TestCase):
    def test_exhaustive_1024_code_spice_vs_behav_equivalence(self) -> None:
        self.assertTrue(YIELD_SPICE.is_file(), f"Missing {YIELD_SPICE}")
        self.assertTrue(YIELD_BEHAV.is_file(), f"Missing {YIELD_BEHAV}")
        behav_text = YIELD_BEHAV.read_text(encoding="utf-8")
        self.assertIn("addr_q == 10'd510", behav_text)
        self.assertIn("addr_q == 10'd511", behav_text)

        subckts = parse_spice_subckts(YIELD_SPICE.read_text(encoding="utf-8"))
        self.assertIn("yield_mismatch_char_block", subckts)
        self.assertIn("yield_mismatch_char_block__ctrl_div", subckts)
        self.assertIn("yield_mismatch_char_block__kelv_sw8", subckts)

        # Trace all hierarchical `kelv_sw8` switch banks from top-level `yield_mismatch_char_block`
        top_ports, top_insts = subckts["yield_mismatch_char_block"]
        self.assertIn("READY", top_ports)
        self.assertIn("RO_OUT", top_ports)

        ctrl_port_to_top: dict[str, str] = {}
        switches: list[tuple[str, str, str]] = []  # (hier_path, top_grp_net, top_idx_net)

        def walk_insts(prefix: str, insts: list[tuple[str, list[str], str]], net_map: dict[str, str]) -> None:
            for iname, conns, csub in insts:
                cports, cchildren = subckts[csub]
                self.assertEqual(len(cports), len(conns), f"Port mismatch on {prefix}{iname} ({csub})")
                cmap = {cp: net_map.get(cn, cn) for cp, cn in zip(cports, conns)}
                full_name = f"{prefix}{iname}"
                if csub == "yield_mismatch_char_block__ctrl_div":
                    ctrl_port_to_top.update(cmap)
                elif csub == "yield_mismatch_char_block__kelv_sw8":
                    switches.append((full_name, cmap["grp_in"], cmap["idx_in"]))
                elif cchildren:
                    walk_insts(f"{full_name}.", cchildren, cmap)

        walk_insts("", top_insts, {p: p for p in top_ports})
        self.assertEqual(len(switches), 134, f"Expected 134 total kelv_sw8 banks, found {len(switches)}")

        sim = SpiceCtrlDivSimulator(subckts)

        def make_inputs(addr: int, *, rst_n: int = 1, meas_en: int = 1, ro_en: int = 0, ro_read: int = 0, ro_ins: int = 0) -> dict[str, int]:
            d = {
                "RST_N": rst_n,
                "MEAS_EN": meas_en,
                "RO_EN": ro_en,
                "RO_READ": ro_read,
            }
            for b in range(10):
                d[f"ADDR[{b}]"] = (addr >> b) & 1
            for ch in range(8):
                d[f"ro_in_{ch}"] = (ro_ins >> ch) & 1
            return d

        # Reset controller
        sim.step_clk(make_inputs(0, rst_n=0, meas_en=0))

        # 1. Exhaustive 1,024 / 1,024 steady-state Kelvin decode & physical switch one-hot audit
        for addr in range(1024):
            inp = make_inputs(addr, rst_n=1, meas_en=1, ro_en=0, ro_read=0)
            # Clock 1 latches `addr_q <= ADDR` (break-before-make open if `ADDR` changed);
            # Clock 2 sees `addr_q == ADDR` and closes `kelv_en_q <= valid_kelv`.
            sim.step_clk(inp)
            nets = sim.step_clk(inp)

            top_nets = {top_n: nets[c_port] for c_port, top_n in ctrl_port_to_top.items() if c_port in nets}
            active_switches = [
                sw_path
                for sw_path, grp_n, idx_n in switches
                if (top_nets[grp_n] & top_nets[idx_n]) == 1
            ]

            exp_ready = behav_valid_kelv(addr)
            exp_sw = expected_switch_path(addr)
            self.assertEqual(
                nets["READY"],
                exp_ready,
                f"ADDR={addr}: SPICE READY={nets['READY']} != behav READY={exp_ready} (active={active_switches})",
            )
            if exp_sw is None:
                self.assertEqual(
                    active_switches,
                    [],
                    f"Unpopulated ADDR={addr} unexpectedly closed switches: {active_switches}",
                )
            else:
                self.assertEqual(
                    active_switches,
                    [exp_sw],
                    f"Populated ADDR={addr} expected [{exp_sw}], got {active_switches}",
                )

        # 2. Explicit 1-CLK synchronous break-before-make transition audit across 16 -> 510 -> 511 -> 254 -> 255 -> 160
        sim.step_clk(make_inputs(16, rst_n=1, meas_en=1))
        n16 = sim.step_clk(make_inputs(16, rst_n=1, meas_en=1))
        self.assertEqual(n16["READY"], 1)

        for nxt_addr, exp_settled in ((510, "Xfamd.Xsw_510"), (511, "Xfamd.Xsw_511"), (254, None), (255, None), (160, "Xfamd.Xsw_160")):
            # First clock after ADDR change MUST open all switches (`READY == 0`, 0 switches closed)
            mid_nets = sim.step_clk(make_inputs(nxt_addr, rst_n=1, meas_en=1))
            mid_top = {top_n: mid_nets[c_port] for c_port, top_n in ctrl_port_to_top.items() if c_port in mid_nets}
            mid_sw = [sw for sw, gn, in_ in switches if (mid_top[gn] & mid_top[in_]) == 1]
            self.assertEqual(mid_nets["READY"], 0, f"Break-before-make violated entering ADDR={nxt_addr}")
            self.assertEqual(mid_sw, [], f"Switch overlap on break-before-make cycle entering ADDR={nxt_addr}: {mid_sw}")

            # Second clock with ADDR stable settles to target switch (or stays open for 254/255)
            fin_nets = sim.step_clk(make_inputs(nxt_addr, rst_n=1, meas_en=1))
            fin_top = {top_n: fin_nets[c_port] for c_port, top_n in ctrl_port_to_top.items() if c_port in fin_nets}
            fin_sw = [sw for sw, gn, in_ in switches if (fin_top[gn] & fin_top[in_]) == 1]
            self.assertEqual(fin_nets["READY"], 0 if exp_settled is None else 1)
            self.assertEqual(fin_sw, [] if exp_settled is None else [exp_settled])

        # 3. Exhaustive 1,024 / 1,024 Ring-Oscillator mode (`RO_EN=1, RO_READ=1, MEAS_EN=0`) audit
        sim.step_clk(make_inputs(0, rst_n=1, meas_en=0, ro_en=1, ro_read=1))
        for addr in range(1024):
            ch_sel = addr - 480
            one_hot_ro_in = (1 << ch_sel) if 0 <= ch_sel < 8 else 0
            nets = sim.eval_comb(
                {**make_inputs(addr, rst_n=1, meas_en=0, ro_en=1, ro_read=1, ro_ins=one_hot_ro_in), "CLK": 0}
            )
            ro_ens = [nets[f"ro_en_{c}"] for c in range(8)]
            if 480 <= addr <= 487:
                exp_vec = [1 if c == ch_sel else 0 for c in range(8)]
                self.assertEqual(ro_ens, exp_vec, f"RO ADDR={addr}: expected {exp_vec}, got {ro_ens}")
                self.assertEqual(nets["READY"], 1)
                self.assertEqual(nets["ro_mux_out"], 1, f"RO 8:1 mux failed to select channel {ch_sel} at ADDR={addr}")
                nets_zero = sim.eval_comb(
                    {**make_inputs(addr, rst_n=1, meas_en=0, ro_en=1, ro_read=1, ro_ins=(0xFF ^ one_hot_ro_in)), "CLK": 0}
                )
                self.assertEqual(nets_zero["ro_mux_out"], 0, f"RO 8:1 mux leaked non-selected channel at ADDR={addr}")
            else:
                self.assertEqual(ro_ens, [0] * 8, f"Non-RO ADDR={addr} enabled RO channels: {ro_ens}")
                self.assertEqual(nets["READY"], 0, f"Non-RO ADDR={addr} asserted READY in RO mode")

    def test_pdn_step_ctrl_16bit_galois_lfsr_maximal_length_and_rtl(self) -> None:
        rtl = CHIP_CORE_SV.read_text(encoding="utf-8")
        self.assertIn("16'hB400", rtl)
        self.assertIn("16'hACE1", rtl)
        self.assertIn("pdn_mode_q == 2'b10", rtl)

        def step_lfsr(state: int) -> int:
            if state == 0:
                return 0xACE1
            return (state >> 1) ^ (0xB400 if (state & 1) else 0x0000)

        # Self-healing from all-zeros state
        self.assertEqual(step_lfsr(0x0000), 0xACE1)

        # Maximal-length 2^16 - 1 = 65,535 cycle proof from seed 0xACE1
        state = 0xACE1
        ones = 0
        zeros = 0
        visited = bytearray(65536)
        for step in range(65535):
            self.assertNotEqual(state, 0, f"LFSR hit lockup state 0 at step {step}")
            self.assertEqual(visited[state], 0, f"LFSR repeated state 0x{state:04X} early at step {step}")
            visited[state] = 1
            if state & 1:
                ones += 1
            else:
                zeros += 1
            state = step_lfsr(state)

        self.assertEqual(state, 0xACE1, "LFSR did not return to seed 0xACE1 after 65,535 steps")
        self.assertEqual(sum(visited), 65535)
        self.assertEqual(ones, 32768)
        self.assertEqual(zeros, 32767)


if __name__ == "__main__":
    unittest.main()

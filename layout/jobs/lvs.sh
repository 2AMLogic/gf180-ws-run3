#!/usr/bin/env bash
#
# Spot/on-demand EC2 job: Stage-2 whole-die physical & transistor-level Foundry
# KLayout gf180mcu.lvs signoff check.
#
# usage, from the source root:
#   layout/jobs/lvs.sh GDS OUTDIR (--pnl FILE | --def FILE)
#                      [--threads N] [--break-pin INST.PIN] [--no-require-vpp-dw2ps]
#
# Executes all three whole-die signoff pillars inside the pinned flake dev shell
# against the pinned open_pdks revision:
#   1. 74-pad COB 37/0 golden mask exactness + BEOL pad/macro pin continuity
#      (scripts/verify_whole_die.py -> OUTDIR/whole_die_physical.json)
#   2. Collision-free whole-die reference SPICE stitching + sha256-audited
#      Foundry gf180mcu.lvs runset staging
#      (scripts/stitch_whole_die_spice.py -> OUTDIR/chip_top.spice,
#       OUTDIR/stitch_manifest.json, OUTDIR/runset_manifest.json)
#   3. Authoritative hierarchical transistor-level Foundry KLayout gf180mcu.lvs
#      (klayout -b -r gf180mcu.lvs -> OUTDIR/chip_top.lvsdb,
#       OUTDIR/chip_top_extracted.cir, OUTDIR/lvs_summary.json,
#       OUTDIR/lvs_findings.txt)
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=nix-env.sh
. "$here/nix-env.sh"

if [ $# -lt 4 ]; then
	ws_log "usage: $0 GDS OUTDIR (--pnl FILE | --def FILE) [--threads N] [--break-pin INST.PIN] [--no-require-vpp-dw2ps]"
	exit 2
fi
gds="$(readlink -f "$1")"
out="$2"
shift 2
if [ ! -s "$gds" ]; then
	ws_log "FATAL: no GDS at $gds"
	exit 2
fi

pnl=""
def_file=""
threads=8
break_pin=""
require_vpp=1
while [ $# -gt 0 ]; do
	case "$1" in
		--no-require-vpp-dw2ps) require_vpp=0 ;;
		--require-vpp-dw2ps) require_vpp=1 ;;
		--pnl | --def | --threads | --break-pin)
			[ $# -ge 2 ] || { ws_log "FATAL: $1 needs a value"; exit 2; }
			case "$1" in
				--pnl) pnl="$(readlink -f "$2")" ;;
				--def) def_file="$(readlink -f "$2")" ;;
				--threads) threads="$2" ;;
				--break-pin) break_pin="$2" ;;
			esac
			shift ;;
		*) ws_log "FATAL: unknown argument: $1"; exit 2 ;;
	esac
	shift
done

if [ -n "$pnl" ] && [ -n "$def_file" ]; then
	ws_log "FATAL: pass either --pnl or --def, not both"
	exit 2
fi
if [ -z "$pnl" ] && [ -z "$def_file" ]; then
	ws_log "FATAL: either --pnl or --def is required"
	exit 2
fi
if [ -n "$pnl" ] && [ ! -s "$pnl" ]; then
	ws_log "FATAL: no PNL Verilog at $pnl"
	exit 2
fi
if [ -n "$def_file" ] && [ ! -s "$def_file" ]; then
	ws_log "FATAL: no DEF at $def_file"
	exit 2
fi

precheck="$PWD/layout/vendor/precheck"
pdk_root="$precheck/gf180mcu"
pdk_name="$(ws_pin wafer_space.pdk.name)"
top="$(ws_pin die.top)"
slot="$(ws_pin die.slot)"
work="$PWD/lvs/work"
mkdir -p "$work"
ws_job_init "$out"
ws_bootstrap "$precheck"

# ---------------------------------------------------------------------------
# Phase 1: Stitch whole-die SPICE reference, stage Foundry gf180mcu.lvs deck,
#          and prove 0 dummy-to-drawn overlap while preparing active-only GDS
# ---------------------------------------------------------------------------
net_args=()
pnl_for_waivers="$pnl"
if [ -n "$pnl" ]; then
	net_args=(--pnl "$pnl")
else
	pnl_for_waivers="$WS_OUT/${top}.reconstructed.pnl.v"
	net_args=(--def "$def_file" --pnl-out "$pnl_for_waivers")
fi

active_gds="$work/${top}_active.gds"
ws_phase "stitch_whole_die_spice + verify CMP dummy-fill isolation top=$top"
ws_nix_develop "$precheck" python3 scripts/stitch_whole_die_spice.py \
	"${net_args[@]}" \
	--pdk-root "$pdk_root" \
	--pdk "$pdk_name" \
	--gds "$gds" \
	--top "$top" \
	--threads "$threads" \
	--out "$WS_OUT/${top}.spice" \
	--manifest-out "$WS_OUT/stitch_manifest.json" \
	--prepare-runset "$work/lvs_runset" \
	--runset-manifest-out "$WS_OUT/runset_manifest.json" \
	--strip-dummy-fill-out "$active_gds" \
	--dummy-fill-report "$WS_OUT/dummy_fill_isolation.json" >>"$WS_OUT/console.log" 2>&1

if [ -n "$break_pin" ]; then
	ws_phase "stitch_whole_die_spice negative control break_pin=$break_pin"
	ws_nix_develop "$precheck" python3 scripts/stitch_whole_die_spice.py \
		"${net_args[@]}" \
		--pdk-root "$pdk_root" \
		--pdk "$pdk_name" \
		--gds "$gds" \
		--top "$top" \
		--break-pin "$break_pin" \
		--out "$WS_OUT/${top}.open.spice" >>"$WS_OUT/console.log" 2>&1
fi

# ---------------------------------------------------------------------------
# Phase 2: Whole-die physical COB 37/0 XOR + BEOL pad/macro pin continuity
#          (auto-waiving only macro pins explicitly left unbound `()` in PNL)
# ---------------------------------------------------------------------------
macro_lef_args=()
for lef in ip/*/lef/*.lef; do
	[ -f "$lef" ] || continue
	base="$(basename "$lef")"
	case "$base" in
		gf180mcu_ws_ip__*) continue ;;
	esac
	macro_lef_args+=(--macro-lef "$lef")
done
vpp_args=()
if [ "$require_vpp" -eq 1 ]; then
	vpp_args+=(--require-vpp-dw2ps)
fi

waiver_args=()
while IFS= read -r wpin; do
	[ -n "$wpin" ] && waiver_args+=(--allow-unconnected-pin "$wpin")
done < <(
	python3 - "$pnl_for_waivers" "$WS_OUT/rtl_unbound_macro_pins.json" <<'PY'
import json, sys
from pathlib import Path
sys.path.insert(0, "scripts")
import stitch_whole_die_spice as swds
import verify_whole_die as vwd

pnl_path, out_json = Path(sys.argv[1]), Path(sys.argv[2])
pnl_mod = swds.parse_powered_verilog(pnl_path.read_text(encoding="utf-8"))
macro_pins = {}
for lef in sorted(Path("ip").glob("*/lef/*.lef")):
    if lef.name.startswith("gf180mcu_ws_ip__"):
        continue
    for mname, lm in vwd.parse_lef_macros(lef.read_text(encoding="utf-8")).items():
        macro_pins[mname] = sorted(lm.pins)

unbound = []
for inst in pnl_mod.instances:
    if inst.master not in macro_pins:
        continue
    bound = {p for p, nets in inst.conns.items() if nets}
    # Also expand bus groups (`row_sel` -> `row_sel[0]`, `row_sel[1]`)
    for bbase, bports in swds._group_subckt_ports_by_bus(macro_pins[inst.master]).items():
        if bbase in bound:
            bound.update(bports)
    for pin in macro_pins[inst.master]:
        if pin not in bound and pin not in vwd.SUPPLY_VDD_NAMES and pin not in vwd.SUPPLY_VSS_NAMES:
            tag = f"{inst.master}.{pin}"
            if tag not in unbound:
                unbound.append(tag)

out_json.write_text(json.dumps({"rtl_unbound_macro_pins": unbound}, indent=2) + "\n", encoding="utf-8")
for item in unbound:
    print(item)
PY
)

ws_phase "verify_whole_die $(basename "$gds") threads=$threads require_vpp=$require_vpp rtl_unbound_waivers=${#waiver_args[@]}"
set +e
ws_nix_develop "$precheck" python3 scripts/verify_whole_die.py "$gds" \
	--top "$top" \
	--slot "$slot" \
	--golden-mask "$precheck/assets/golden_masks/mask_${slot}.gds" \
	--threads "$threads" \
	--require-hv-in-core \
	"${vpp_args[@]}" \
	"${macro_lef_args[@]}" \
	"${waiver_args[@]}" \
	--json-out "$WS_OUT/whole_die_physical.json" >>"$WS_OUT/console.log" 2>&1
phys_rc=$?
set -e
ws_log "verify_whole_die exit=$phys_rc"

# ---------------------------------------------------------------------------
# Phase 3: Foundry KLayout gf180mcu.lvs whole-die transistor-level extraction
# ---------------------------------------------------------------------------
lvs_common_rd=(
	-rd "input=$active_gds"
	-rd "topcell=$top"
	-rd "thr=$threads"
	-rd "metal_level=5LM"
	-rd "metal_top=11K"
	-rd "poly_res=1k"
	-rd "mim_option=B"
	-rd "mim_cap=2"
	-rd "combine=true"
	-rd "purge=true"
	-rd "top_lvl_pins=true"
	-rd "run_mode=deep"
)

ws_phase "klayout gf180mcu.lvs $(basename "$gds") thr=$threads"
set +e
ws_nix_develop "$precheck" klayout -b -r "$work/lvs_runset/gf180mcu.lvs" \
	"${lvs_common_rd[@]}" \
	-rd "schematic=$WS_OUT/${top}.spice" \
	-rd "report=$WS_OUT/${top}.lvsdb" \
	-rd "target_netlist=$WS_OUT/${top}_extracted.cir" >>"$WS_OUT/console.log" 2>&1
kl_rc=$?
set -e
ws_log "klayout gf180mcu.lvs exit=$kl_rc"

if [ ! -s "$WS_OUT/${top}.lvsdb" ]; then
	ws_log "FATAL: klayout gf180mcu.lvs did not produce $WS_OUT/${top}.lvsdb"
	exit 2
fi

ws_phase "summarize ${top}.lvsdb"
ws_nix_develop "$precheck" python3 scripts/stitch_whole_die_spice.py \
	--summarize-lvsdb "$WS_OUT/${top}.lvsdb" \
	--summary-json "$WS_OUT/lvs_summary.json" \
	--findings-txt "$WS_OUT/lvs_findings.txt" >>"$WS_OUT/console.log" 2>&1

neg_ok=1
if [ -n "$break_pin" ]; then
	ws_phase "klayout gf180mcu.lvs negative control ($break_pin)"
	set +e
	ws_nix_develop "$precheck" klayout -b -r "$work/lvs_runset/gf180mcu.lvs" \
		"${lvs_common_rd[@]}" \
		-rd "schematic=$WS_OUT/${top}.open.spice" \
		-rd "report=$WS_OUT/${top}_open_control.lvsdb" \
		-rd "target_netlist=$WS_OUT/${top}_open_extracted.cir" >>"$WS_OUT/console.log" 2>&1
	set -e
	if [ -s "$WS_OUT/${top}_open_control.lvsdb" ]; then
		ws_nix_develop "$precheck" python3 scripts/stitch_whole_die_spice.py \
			--summarize-lvsdb "$WS_OUT/${top}_open_control.lvsdb" \
			--summary-json "$WS_OUT/lvs_open_control_summary.json" \
			--findings-txt "$WS_OUT/lvs_open_control_findings.txt" >>"$WS_OUT/console.log" 2>&1
		if python3 -c 'import json,sys; sys.exit(0 if not json.load(open(sys.argv[1]))["matched"] else 1)' \
			"$WS_OUT/lvs_open_control_summary.json"; then
			ws_log "Negative control ($break_pin) rightly rejected by LVS"
		else
			ws_log "FATAL: Negative control ($break_pin) FALSELY MATCHED LVS!"
			neg_ok=0
		fi
	else
		neg_ok=0
	fi
fi

lvs_matched=0
if [ "$kl_rc" -eq 0 ] && python3 -c 'import json,sys; sys.exit(0 if json.load(open(sys.argv[1]))["matched"] else 1)' \
	"$WS_OUT/lvs_summary.json"; then
	lvs_matched=1
fi

final_rc=0
if [ "$phys_rc" -ne 0 ] || [ "$lvs_matched" -ne 1 ] || [ "$neg_ok" -ne 1 ]; then
	final_rc=1
fi

ws_phase "done: lvs_matched=$lvs_matched phys_rc=$phys_rc neg_ok=$neg_ok exit=$final_rc"
exit "$final_rc"

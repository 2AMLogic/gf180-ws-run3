#!/usr/bin/env bash
#
# Spot job: build this repository's committed die to chip_top.gds (issue gf180-cryo-char#4).
#
# Runs from the source root of the tarball layout/spot.py staged: this repo's
# committed build inputs (Makefile, flake.nix, flake.lock, shell.nix, ip/,
# layout/, librelane/, src/) at one commit. Every Makefile variable is passed
# from layout/toolchain.json, so the build uses the pinned slot, foundry
# libraries and target rather than whatever the Makefile defaults to on the day.
#
# Declared output, build/out/: chip_top.gds, build.json, console.log,
# tools.json, phases.txt and, when the flow wrote one, metrics.json. A GDS
# that is not produced is a failed shard (the runner exits 3 on a missing
# declared output), never a pass.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=nix-env.sh
. "$here/nix-env.sh"

out=build/out
ws_job_init "$out"

slot="$(ws_pin wafer_space.template.slot)"
scl="$(ws_pin wafer_space.template.scl)"
pad="$(ws_pin wafer_space.template.pad)"
sram="$(ws_pin wafer_space.template.sram)"
target=librelane-fast
make_vars=(SLOT="$slot" SCL="$scl" PAD="$pad" SRAM="$sram")

ws_bootstrap . "${make_vars[@]}"

ws_phase "make $target ${make_vars[*]}"
# The job has no artifact broker: the submitting host showed custody of each stored
# layout and put it in this tarball, and the flow re-hashes it here before reading it.
if ! ws_nix_develop . make "$target" "${make_vars[@]}" STORED_LAYOUTS=rehash >>"$out/console.log" 2>&1; then
	run_dir="$(find librelane/runs -mindepth 1 -maxdepth 1 -type d 2>/dev/null | sort | tail -n 1 || true)"
	if [ -n "$run_dir" ]; then
		cp "$run_dir"/*-netgen-lvs/reports/lvs.netgen.* "$out/" 2>/dev/null || true
		cp "$run_dir"/*-magic-spiceextraction/magic-spiceextraction.log "$out/" 2>/dev/null || true
		cp "$run_dir"/*-openroad-globalrouting/openroad-globalrouting.log "$out/" 2>/dev/null || true
		cp "$run_dir"/final/pnl/*.pnl.v "$out/" 2>/dev/null || true
		cp "$run_dir"/final/gds/*.gds "$out/" 2>/dev/null || true
	fi
	exit 2
fi
gds=final/gds/chip_top.gds
if [ ! -s "$gds" ]; then
	ws_log "FATAL: make $target succeeded without producing $gds"
	exit 1
fi
cp "$gds" "$out/chip_top.gds"
run_dir="$(find librelane/runs -mindepth 1 -maxdepth 1 -type d | sort | tail -n 1)"
if [ -f "$run_dir/final/metrics.json" ]; then
	cp "$run_dir/final/metrics.json" "$out/metrics.json"
fi
if compgen -G "$run_dir/final/pnl/*.pnl.v" >/dev/null; then
	cp "$run_dir"/final/pnl/*.pnl.v "$out/"
fi
png="$(find final "$run_dir" -type f -name '*.png' 2>/dev/null | sort | tail -n 1 || true)"
if [ -n "$png" ] && [ -s "$png" ]; then
	cp "$png" "$out/chip_top.png"
fi

python3 "$LAYOUT_JOBS_HELPER" build "$out" "$gds" "$run_dir" "$target" "${make_vars[@]}"
ws_phase "done: chip_top.gds $(sha256sum "$out/chip_top.gds" | cut -d' ' -f1)"

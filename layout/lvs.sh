#!/usr/bin/env bash
#
# Run Stage-2 whole-die physical & transistor-level Foundry KLayout gf180mcu.lvs
# on the EC2 batch fleet. Heavy full-die LVS never executes locally; see CLAUDE.md.
#
#   layout/lvs.sh check
#   layout/lvs.sh submit --gds FILE (--pnl FILE | --def FILE) --label NAME
#                        [--threads N] [--break-pin INST.PIN]
#                        [--no-require-vpp-dw2ps] [--on-demand]
#   layout/lvs.sh collect GROUP [--wait SECONDS]
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
exec python3 -m layout.spot lvs "$@"

# 20261209-060941-75081fb-a4-r6c-signoff

**Status**: pass

## Created (UTC)

- "2026-12-09T06:09:41+00:00"

## Repo commit

- "75081fb2d65b61660cf7a80f8a3ec212d41e3b16"

## Pins

- **die**:
  - **dbu_um**: 0.001
  - **height_um**: 5122
  - **slot**: 1x1
  - **top**: chip_top
  - **width_um**: 3932
- **klayout_package_min**: 0.30
- **klt_install**: git+https://github.com/2AMLogic/klayout-tools@7ccd868794371c038f08a74a40a7c06de809e774
- **klt_last_verified_commit**: 7ccd868794371c038f08a74a40a7c06de809e774
- **klt_required_commands**: ["stats", "cells", "artifact"]
- **nix**:
  - **sha256**: 06016b9166b4461c331969df803d86a0f9781d783c443adfd2067560c8a2bab5
  - **url**: https://releases.nixos.org/nix/nix-2.28.4/nix-2.28.4-x86_64-linux.tar.xz
  - **version**: 2.28.4
- **wafer_space**:
  - **pdk**:
    - **delivered_by**: ciel
    - **name**: gf180mcuD
    - **open_pdks_commit**: 90e033ba34bd5ee3091c8ea0d61c04c5f038fd74
  - **precheck**:
    - **commit**: 2b68a0be44a27d319cd87eb17259a815968503af
    - **repo**: https://github.com/wafer-space/gf180mcu-precheck
  - **template**:
    - **commit**: 64eb55cdb1455d970d25f417206f8b1a102a71e8
    - **pad**: gf180mcu_fd_io
    - **repo**: https://github.com/wafer-space/gf180mcu-project-template
    - **scl**: gf180mcu_fd_sc_mcu7t5v0
    - **slot**: 1x1
    - **sram**: gf180mcu_fd_ip_sram
    - **target**: librelane-condensed

## Source tarball SHA-256

- "36c18005bdc337cad7b7672dda3dc4ee362bf18e6bf75737f5545669dda24880"

## Job

- **group**: ws3-lvs-a4-r6c-h2
- **shard**: s00
- **state**: done
- **ok**: true
- **exit_code**: 0
- **failure_reason**: null
- **wall_seconds**: 4991
- **instance_type**: m7i.8xlarge
- **image_id**: EC2_IMAGE_1
- **retry_count**: 0
- **started_at**: 2026-12-09T04:43:16Z
- **outputs**:
  - **found**: ["lvs/out"]
  - **missing**: []

## Input

- **bytes**: 176755904
- **label**: a4-r6c-signoff
- **netlist**:
  - **bytes**: 11991592
  - **kind**: pnl
  - **sha256**: 49e21a9e3ceaac59db4d5337cab717abbee08a76d53c15df955e874bb7555d9e
- **sha256**: 1561ab983c514b9caa65d13031cb937a4540d6fc0da2222d516bc80f53fc0451

## Tools

- **klayout**: KLayout 0.30.13
- **librelane**: 3.1.0.dev8
- **magic**: 8.3.706
- **nix**: nix (Nix) 2.28.4
- **openroad**: 26Q4
- **paths**:
  - **klayout**: /nix/store/fcdv9v2963qrv2fgwj9apsdf4552lihz-devshell-dir/bin/klayout
  - **magic**: /nix/store/fcdv9v2963qrv2fgwj9apsdf4552lihz-devshell-dir/bin/magic
  - **openroad**: /nix/store/fcdv9v2963qrv2fgwj9apsdf4552lihz-devshell-dir/bin/openroad
  - **yosys**: /nix/store/fcdv9v2963qrv2fgwj9apsdf4552lihz-devshell-dir/bin/yosys
- **python**: Python 3.13.13
- **yosys**: Yosys 0.70 (git sha1 28ba3cb926fe376fa05ebfc1b921747d011d4557, Release, Clang /nix/store/874j5xydsj6nr6i1zdrjvhln5gmxvvrr-clang-wrapper-21.1.8/bin/clang++ 21.1.8)

## Whole die physical passed

- true

## Lvs summary

- **circuit_pair_counts**:
  - **match_with_warning**: 0
  - **matched**: 250
  - **non_matching**: 0
  - **total**: 250
- **lvsdb_path**: /var/tmp/eda-job-ws3-lvs-a4-r6c-h2-s00/src/lvs/out/chip_top.lvsdb
- **lvsdb_sha256**: daea049108e269bfed1cb751a9ed9c7e4306d901e24dfdbd87e3b2c4d5ceac6a
- **matched**: true
- **non_matching_circuits**: []
- **overall_xref_status**: Match
- **top_tree_device_counts**:
  - **layout**:
    - **cap_mim_2f0ff**: 75
    - **cap_nmos_03v3**: 355
    - **cap_nmos_03v3_b**: 4
    - **cap_nmos_06v0**: 1434
    - **cap_nmos_06v0_b**: 1
    - **cap_pmos_03v3**: 321
    - **diode_dw2ps_06v0**: 1
    - **diode_nd2ps_06v0**: 9
    - **diode_pd2nw_06v0**: 270
    - **efuse**: 64
    - **nfet_03v3**: 2413
    - **nfet_05v0**: 259782
    - **nfet_06v0**: 3342
    - **nfet_06v0_dss**: 216
    - **nfet_06v0_nvt**: 12
    - **nfet_10v0_asym**: 481
    - **nplus_u**: 1
    - **npolyf_u**: 1
    - **pfet_03v3**: 2313
    - **pfet_05v0**: 260185
    - **pfet_06v0**: 3176
    - **pfet_06v0_dss**: 216
    - **pnp_05p00x05p00**: 3
    - **pplus_u**: 1
    - **ppolyf_u**: 137
    - **ppolyf_u_1k**: 37
    - **ppolyf_u_1k_6p0**: 7
    - **rm2**: 22
    - **rm3**: 1
    - **rm4**: 5
    - **tm11k**: 19
  - **layout_total**: 534904
  - **schematic**:
    - **cap_mim_2f0ff**: 75
    - **cap_nmos_03v3**: 355
    - **cap_nmos_03v3_b**: 4
    - **cap_nmos_06v0**: 1434
    - **cap_nmos_06v0_b**: 1
    - **cap_pmos_03v3**: 321
    - **diode_dw2ps_06v0**: 1
    - **diode_nd2ps_06v0**: 9
    - **diode_pd2nw_06v0**: 270
    - **efuse**: 64
    - **nfet_03v3**: 2413
    - **nfet_05v0**: 259782
    - **nfet_06v0**: 3342
    - **nfet_06v0_dss**: 216
    - **nfet_06v0_nvt**: 12
    - **nfet_10v0_asym**: 481
    - **nplus_u**: 1
    - **npolyf_u**: 1
    - **pfet_03v3**: 2313
    - **pfet_05v0**: 260185
    - **pfet_06v0**: 3176
    - **pfet_06v0_dss**: 216
    - **pnp_05p00x05p00**: 3
    - **pplus_u**: 1
    - **ppolyf_u**: 137
    - **ppolyf_u_1k**: 37
    - **ppolyf_u_1k_6p0**: 7
    - **rm2**: 22
    - **rm3**: 1
    - **rm4**: 5
    - **tm11k**: 19
  - **schematic_total**: 534904

## Open control

- **break_pin**: bidir[14].pad.PAD
- **fault_detected**: true
- **injected_fault_nets**: ["__OPEN_BIDIR_14__PAD_PAD"]
- **layout_top_net_count**: 20167
- **open_schematic_top_net_count**: 20232
- **open_spice_path**: /var/tmp/eda-job-ws3-lvs-a4-r6c-h2-s00/src/lvs/out/chip_top.open.spice
- **overall_matched**: false
- **pos_lvsdb_path**: /var/tmp/eda-job-ws3-lvs-a4-r6c-h2-s00/src/lvs/out/chip_top.lvsdb
- **positive_schematic_top_net_count**: 20231
- **top_circuit_status**: Skipped
- **top_unmatched_nets_sample**: []

## Runset

- **pdk_sources**: ["open_pdks 90e033ba34bd5ee3091c8ea0d61c04c5f038fd74"]

## Evidence

- [{"path": "console.log", "sha256": "32c3ce857e4516c23328337a7161460ea948c8440f4ce3a2cd309c24faf2b334", "bytes": 98071}, {"path": "dummy_fill_isolation.json", "sha256": "3245a510c017ed8e2f729cb68de9f0681b53ccfd6b8d6e4d7ab326e53e5ce1e0", "bytes": 5339}, {"path": "harness.log", "sha256": "fa065048db1587ec95517823ac6cb254e67601fbbab93e03f7efeb2a6a1eec22", "bytes": 3126}, {"path": "lvs_findings.txt", "sha256": "6518b6e384403d3006138b02cfea0647266372eb38b757e4ad7cd709439d84bf", "bytes": 2462}, {"path": "lvs_open_control_summary.json", "sha256": "2252effd61c29c224c8d994070da12d8993f39f3337663e31f95c9702c4e43bd", "bytes": 529}, {"path": "lvs_summary.json", "sha256": "0d0f898c269213c05b8cc8eb8c7153eecb7a8db06b19ed6560a9dc269044a2c3", "bytes": 2069}, {"path": "phases.txt", "sha256": "8315d18e176db14ff1b0e459357895fe6bca3b56a9868f9f0c688aab5b4fe8d0", "bytes": 909}, {"path": "rtl_unbound_macro_pins.json", "sha256": "03cf98b7bab67e8f641712c9a99afc264e08b51bd4bbe514b4a10ab7410aaa0c", "bytes": 1928}, {"path": "run.json", "sha256": "1f5f84d4b4a94a0aa15870e72f32bdd091d1001ff51031ef2011e55967e8c717", "bytes": 610}, {"path": "runset_manifest.json", "sha256": "ab482b4f7ca976a27b374f6a7a08126b6f620357876730816fb6ad7c03be2ea4", "bytes": 3228}, {"path": "status.json", "sha256": "eac00570c38783b190384ee2762b44dcc5d578cc088b35648bfc44a293931410", "bytes": 523}, {"path": "stitch_manifest.json", "sha256": "792ec5288702b816665f1ec452a8013396011903ead25f237abba20800296078", "bytes": 78943}, {"path": "tools.json", "sha256": "c8862097bbfdec6f7dee747c72a0a03a5e4032ea48ee441fb4bb10db258bed59", "bytes": 703}, {"path": "whole_die_physical.json", "sha256": "bea05883767705db0c405622489511947789822942ccf13d855ac4f51532d594", "bytes": 13963}]

# 20261208-154617-d091234-b0-signoff

**Status**: pass

## Created (UTC)

- "2026-12-08T15:46:17+00:00"

## Repo commit

- "d09123429778006d701313887ab1fb461c2ce102"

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

- "500c3d51b85357e5ce7808292c1ba8dc67a92abd20642235d75bba47be05cb13"

## Job

- **group**: ws3-lvs-b0-signoff
- **shard**: s00
- **state**: done
- **ok**: true
- **exit_code**: 0
- **failure_reason**: null
- **wall_seconds**: 2828
- **instance_type**: m6i.4xlarge
- **image_id**: EC2_IMAGE_1
- **retry_count**: 0
- **started_at**: 2026-12-08T14:57:59Z
- **outputs**:
  - **found**: ["lvs/out"]
  - **missing**: []

## Input

- **bytes**: 169918378
- **label**: b0-signoff
- **netlist**:
  - **bytes**: 6575078
  - **kind**: pnl
  - **sha256**: 110a5b5bfa842cdb18d29e819ce3e87a529b63a565b09e0b490a2a2bc7564b8b
- **sha256**: 6ae584694678d40cfcf37d97036f7ce58078734ca6905bfd7785dabae14bf4ee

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
  - **matched**: 231
  - **non_matching**: 0
  - **total**: 231
- **lvsdb_path**: /var/tmp/eda-job-ws3-lvs-b0-signoff-s00/src/lvs/out/chip_top.lvsdb
- **lvsdb_sha256**: 1a31cae55b7e23a139be621f0bb3b96ff3b1a36783c96d053ff1ad02c31bc3c8
- **matched**: true
- **non_matching_circuits**: []
- **overall_xref_status**: Match
- **top_tree_device_counts**:
  - **layout**:
    - **cap_mim_2f0ff**: 99
    - **cap_nmos_03v3**: 355
    - **cap_nmos_03v3_b**: 14
    - **cap_nmos_06v0**: 1434
    - **cap_nmos_06v0_b**: 11
    - **cap_pmos_03v3**: 321
    - **diode_dw2ps_06v0**: 1
    - **diode_nd2ps_06v0**: 31
    - **diode_pd2nw_06v0**: 267
    - **efuse**: 256
    - **nfet_03v3**: 3473
    - **nfet_05v0**: 194103
    - **nfet_06v0**: 5147
    - **nfet_06v0_dss**: 216
    - **nfet_06v0_nvt**: 12
    - **nfet_10v0_asym**: 481
    - **nplus_u**: 1
    - **npolyf_u**: 1
    - **pfet_03v3**: 3331
    - **pfet_05v0**: 194505
    - **pfet_06v0**: 4762
    - **pfet_06v0_dss**: 216
    - **pnp_05p00x05p00**: 3
    - **pplus_u**: 1
    - **ppolyf_u**: 162
    - **ppolyf_u_1k**: 30
    - **ppolyf_u_1k_6p0**: 24
    - **rm1**: 15
    - **rm2**: 37
    - **rm3**: 19
    - **rm4**: 84
    - **tm11k**: 97
  - **layout_total**: 409509
  - **schematic**:
    - **cap_mim_2f0ff**: 99
    - **cap_nmos_03v3**: 355
    - **cap_nmos_03v3_b**: 14
    - **cap_nmos_06v0**: 1434
    - **cap_nmos_06v0_b**: 11
    - **cap_pmos_03v3**: 321
    - **diode_dw2ps_06v0**: 1
    - **diode_nd2ps_06v0**: 31
    - **diode_pd2nw_06v0**: 267
    - **efuse**: 256
    - **nfet_03v3**: 3473
    - **nfet_05v0**: 194103
    - **nfet_06v0**: 5147
    - **nfet_06v0_dss**: 216
    - **nfet_06v0_nvt**: 12
    - **nfet_10v0_asym**: 481
    - **nplus_u**: 1
    - **npolyf_u**: 1
    - **pfet_03v3**: 3331
    - **pfet_05v0**: 194505
    - **pfet_06v0**: 4762
    - **pfet_06v0_dss**: 216
    - **pnp_05p00x05p00**: 3
    - **pplus_u**: 1
    - **ppolyf_u**: 162
    - **ppolyf_u_1k**: 30
    - **ppolyf_u_1k_6p0**: 24
    - **rm1**: 15
    - **rm2**: 37
    - **rm3**: 19
    - **rm4**: 84
    - **tm11k**: 97
  - **schematic_total**: 409509

## Open control

- **break_pin**: bidir[14].pad.PAD
- **fault_detected**: true
- **injected_fault_nets**: ["__OPEN_BIDIR_14__PAD_PAD"]
- **layout_top_net_count**: 6327
- **open_schematic_top_net_count**: 6392
- **open_spice_path**: /var/tmp/eda-job-ws3-lvs-b0-signoff-s00/src/lvs/out/chip_top.open.spice
- **overall_matched**: false
- **pos_lvsdb_path**: /var/tmp/eda-job-ws3-lvs-b0-signoff-s00/src/lvs/out/chip_top.lvsdb
- **positive_schematic_top_net_count**: 6391
- **top_circuit_status**: NoMatch
- **top_unmatched_nets_sample**:
  - layout_net: None, open_schematic_net: __OPEN_BIDIR_14__PAD_PAD, status: Mismatch
  - layout_net: hv_PAD[0], open_schematic_net: HV_PAD[0], status: Mismatch

## Runset

- **pdk_sources**: ["open_pdks 90e033ba34bd5ee3091c8ea0d61c04c5f038fd74"]

## Evidence

- [{"path": "console.log", "sha256": "f27ad8fee19e59d463793810bbd8e054345b1ca6c504e771de2a5f7d4fe3774f", "bytes": 97857}, {"path": "dummy_fill_isolation.json", "sha256": "7de72e61aeedd30f0415a098fffbccab212342788c7e4110fe6f3f8eeaf892ba", "bytes": 2034}, {"path": "harness.log", "sha256": "96f450ba37fe6601f0f8a5802146388101c8c906d5f8f36fffc6f1ffca33e834", "bytes": 3120}, {"path": "lvs_findings.txt", "sha256": "17c9bde407c2f332108019c92dd5a57e509909998a1a22b3fe42d0b5b5d6b2e8", "bytes": 2529}, {"path": "lvs_open_control_summary.json", "sha256": "4c7c869ce08d760a13805d0a45b1b20d203e8f312d33ed2ff2e89c9584c9020a", "bytes": 766}, {"path": "lvs_summary.json", "sha256": "bdca48a046f3e0f6feed933450718693e37fb004e78ee92cfd6f5dbabe0cfef6", "bytes": 2118}, {"path": "phases.txt", "sha256": "27d32acd56e4b305ad5fbe23a6998203a2e3aeaff7299f3174404228453ab1cb", "bytes": 901}, {"path": "rtl_unbound_macro_pins.json", "sha256": "03cf98b7bab67e8f641712c9a99afc264e08b51bd4bbe514b4a10ab7410aaa0c", "bytes": 1928}, {"path": "run.json", "sha256": "d466dd3733c343af244362e86864cba1c941e7b6331192c4972885a4b3cda419", "bytes": 610}, {"path": "runset_manifest.json", "sha256": "0e3f60cd64e65ebfbf2111be272fc109497f22ed7c3f82344a086a59f6d8f8c4", "bytes": 3231}, {"path": "status.json", "sha256": "79d59b50f36ac5bf7994df9991c5173d6a893b5446c96abe4022f1ed80a25357", "bytes": 528}, {"path": "stitch_manifest.json", "sha256": "259954ea8548c6e5c3e51fa4a8bcfd34bdf956bf12631bce1647613f4740fbd3", "bytes": 3171}, {"path": "tools.json", "sha256": "c8862097bbfdec6f7dee747c72a0a03a5e4032ea48ee441fb4bb10db258bed59", "bytes": 703}, {"path": "whole_die_physical.json", "sha256": "8a79c138b0d156fce7fdbb8ec4297274b6a25330c815b73f583bfc7bfd252a5a", "bytes": 15992}]

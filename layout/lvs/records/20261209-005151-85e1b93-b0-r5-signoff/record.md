# 20261209-005151-85e1b93-b0-r5-signoff

**Status**: pass

## Created (UTC)

- "2026-12-09T00:51:51+00:00"

## Repo commit

- "85e1b9396295f33341eadfe7b4de4b19a51e30a4"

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

- "dcd6d69b63b5c77a5e4a647cf425b005c7df1a6035c86c812bd4d737da4e284b"

## Job

- **group**: ws3-lvs-b0-r5c-signoff
- **shard**: s00
- **state**: done
- **ok**: true
- **exit_code**: 0
- **failure_reason**: null
- **wall_seconds**: 2206
- **instance_type**: m6i.4xlarge
- **image_id**: EC2_IMAGE_1
- **retry_count**: 0
- **started_at**: 2026-12-08T23:38:03Z
- **outputs**:
  - **found**: ["lvs/out"]
  - **missing**: []

## Input

- **bytes**: 170182570
- **label**: b0-r5-signoff
- **netlist**:
  - **bytes**: 6583786
  - **kind**: pnl
  - **sha256**: a98a66967dbba25c8906e9501e99eb8635c4604754f36627c859f52c57c87497
- **sha256**: fdc5c2fc2627e0e002d16eebc450ccf52f28a0f3e4d29b77abb213b46204a2aa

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
  - **matched**: 229
  - **non_matching**: 0
  - **total**: 229
- **lvsdb_path**: /var/tmp/eda-job-ws3-lvs-b0-r5c-signoff-s00/src/lvs/out/chip_top.lvsdb
- **lvsdb_sha256**: 4463956f073aa6c5cd2c56e25e58164797d32d3615aca48a7e374cdf08ec16ca
- **matched**: true
- **non_matching_circuits**: []
- **overall_xref_status**: Match
- **top_tree_device_counts**:
  - **layout**:
    - **cap_mim_2f0ff**: 110
    - **cap_nmos_03v3**: 355
    - **cap_nmos_03v3_b**: 14
    - **cap_nmos_06v0**: 1434
    - **cap_nmos_06v0_b**: 11
    - **cap_pmos_03v3**: 321
    - **diode_dw2ps_06v0**: 1
    - **diode_nd2ps_06v0**: 32
    - **diode_pd2nw_06v0**: 268
    - **efuse**: 256
    - **nfet_03v3**: 3473
    - **nfet_05v0**: 194260
    - **nfet_06v0**: 5147
    - **nfet_06v0_dss**: 216
    - **nfet_06v0_nvt**: 12
    - **nfet_10v0_asym**: 481
    - **nplus_u**: 1
    - **npolyf_u**: 1
    - **pfet_03v3**: 3331
    - **pfet_05v0**: 194649
    - **pfet_06v0**: 4762
    - **pfet_06v0_dss**: 216
    - **pnp_05p00x05p00**: 3
    - **pplus_u**: 1
    - **ppolyf_u**: 162
    - **ppolyf_u_1k**: 41
    - **ppolyf_u_1k_6p0**: 24
    - **rm1**: 15
    - **rm2**: 37
    - **rm3**: 19
    - **rm4**: 84
    - **tm11k**: 97
  - **layout_total**: 409834
  - **schematic**:
    - **cap_mim_2f0ff**: 110
    - **cap_nmos_03v3**: 355
    - **cap_nmos_03v3_b**: 14
    - **cap_nmos_06v0**: 1434
    - **cap_nmos_06v0_b**: 11
    - **cap_pmos_03v3**: 321
    - **diode_dw2ps_06v0**: 1
    - **diode_nd2ps_06v0**: 32
    - **diode_pd2nw_06v0**: 268
    - **efuse**: 256
    - **nfet_03v3**: 3473
    - **nfet_05v0**: 194260
    - **nfet_06v0**: 5147
    - **nfet_06v0_dss**: 216
    - **nfet_06v0_nvt**: 12
    - **nfet_10v0_asym**: 481
    - **nplus_u**: 1
    - **npolyf_u**: 1
    - **pfet_03v3**: 3331
    - **pfet_05v0**: 194649
    - **pfet_06v0**: 4762
    - **pfet_06v0_dss**: 216
    - **pnp_05p00x05p00**: 3
    - **pplus_u**: 1
    - **ppolyf_u**: 162
    - **ppolyf_u_1k**: 41
    - **ppolyf_u_1k_6p0**: 24
    - **rm1**: 15
    - **rm2**: 37
    - **rm3**: 19
    - **rm4**: 84
    - **tm11k**: 97
  - **schematic_total**: 409834

## Open control

- **break_pin**: bidir[14].pad.PAD
- **fault_detected**: true
- **injected_fault_nets**: ["__OPEN_BIDIR_14__PAD_PAD"]
- **layout_top_net_count**: 6295
- **open_schematic_top_net_count**: 6360
- **open_spice_path**: /var/tmp/eda-job-ws3-lvs-b0-r5c-signoff-s00/src/lvs/out/chip_top.open.spice
- **overall_matched**: false
- **pos_lvsdb_path**: /var/tmp/eda-job-ws3-lvs-b0-r5c-signoff-s00/src/lvs/out/chip_top.lvsdb
- **positive_schematic_top_net_count**: 6359
- **top_circuit_status**: NoMatch
- **top_unmatched_nets_sample**:
  - layout_net: None, open_schematic_net: __OPEN_BIDIR_14__PAD_PAD, status: Mismatch
  - layout_net: hv_PAD[0], open_schematic_net: HV_PAD[0], status: Mismatch

## Runset

- **pdk_sources**: ["open_pdks 90e033ba34bd5ee3091c8ea0d61c04c5f038fd74"]

## Evidence

- [{"path": "console.log", "sha256": "0064c4a23b570355c77e928b4b67637ab5b160d7377afd6ae5923727b922ccb7", "bytes": 98015}, {"path": "dummy_fill_isolation.json", "sha256": "c143449ee633d6c186d2f6c88beee52fbad0a3a06b1ea55dc0586e157f9ac78c", "bytes": 2045}, {"path": "harness.log", "sha256": "eeb085ac539f597b88b9c56ac1c9bb12e61400f855a08c138407af7eb4e094f4", "bytes": 3130}, {"path": "lvs_findings.txt", "sha256": "0c374335ba5b5ed50446d215687ccf62739afe24ac66f23d5ba67df7af3ab9a7", "bytes": 2529}, {"path": "lvs_open_control_summary.json", "sha256": "b4595cc76c267b554e1091c9cf920782eef1b5e6667f93d2bea37af99cca5f50", "bytes": 774}, {"path": "lvs_summary.json", "sha256": "862e48950303ca4d10901a33a76eac243f5bcda3572ebede3dabd5599451c3c7", "bytes": 2124}, {"path": "phases.txt", "sha256": "33124a684741ac456edb8b160fa8c3f2a8d2534825cacd0b2590b909de14d844", "bytes": 907}, {"path": "rtl_unbound_macro_pins.json", "sha256": "03cf98b7bab67e8f641712c9a99afc264e08b51bd4bbe514b4a10ab7410aaa0c", "bytes": 1928}, {"path": "run.json", "sha256": "18ac3903cf179a929240b6b6caf43146b1777451fc900f98f8268f5ef51b7347", "bytes": 610}, {"path": "runset_manifest.json", "sha256": "3cc633951418e1cc62829ca8379a2b61242c0fde91d58deeb4c62e753e6c8ad9", "bytes": 3243}, {"path": "status.json", "sha256": "1e09c8a4c631e0cc8dcd5310ea005fd80b3e9f3c9c8c5c0d8228e73a89ef84b5", "bytes": 532}, {"path": "stitch_manifest.json", "sha256": "63f8560037ba18bc1889e2d51aa91c08c540105e657c74d7d514f7ed78e758f7", "bytes": 3215}, {"path": "tools.json", "sha256": "c8862097bbfdec6f7dee747c72a0a03a5e4032ea48ee441fb4bb10db258bed59", "bytes": 703}, {"path": "whole_die_physical.json", "sha256": "7c7210ae74276257606d661a4834963482925e5f17414a23b23a7ffbf04e5341", "bytes": 16003}]

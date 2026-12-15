# 20261214-224732-d069837-a5-signoff

**Status**: pass

## Created (UTC)

- "2026-12-14T22:47:32+00:00"

## Repo commit

- "d069837b318d6dccb2788a6689c0252d202e7bf2"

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

- "b6c460ca8ac3b9220d98be7e9ecd0f74c51c24cf5e1a5107e86fe36094e366cb"

## Job

- **group**: ws3-lvs-20261214T175816Z
- **shard**: s00
- **state**: done
- **ok**: true
- **exit_code**: 0
- **failure_reason**: null
- **wall_seconds**: 7041
- **instance_type**: m6i.8xlarge
- **image_id**: EC2_IMAGE_1
- **retry_count**: 1
- **started_at**: 2026-12-14T20:49:12Z
- **outputs**:
  - **found**: ["lvs/out"]
  - **missing**: []

## Input

- **bytes**: 176755010
- **label**: a5-signoff
- **netlist**:
  - **bytes**: 11991592
  - **kind**: pnl
  - **sha256**: 49e21a9e3ceaac59db4d5337cab717abbee08a76d53c15df955e874bb7555d9e
- **sha256**: f1d4f6b426e7bc6a5405672cfde6ebf99c8ae6639cd295d82eecee54394c33ee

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
- **lvsdb_path**: /var/tmp/eda-job-ws3-lvs-20261214T175816Z-s00/src/lvs/out/chip_top.lvsdb
- **lvsdb_sha256**: 1ed240dd85ed9d39de69a831d677ea73049beab770a4c077fbc1d98bf0e660cf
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
- **open_spice_path**: /var/tmp/eda-job-ws3-lvs-20261214T175816Z-s00/src/lvs/out/chip_top.open.spice
- **overall_matched**: false
- **pos_lvsdb_path**: /var/tmp/eda-job-ws3-lvs-20261214T175816Z-s00/src/lvs/out/chip_top.lvsdb
- **positive_schematic_top_net_count**: 20231
- **top_circuit_status**: Skipped
- **top_unmatched_nets_sample**: []

## Runset

- **pdk_sources**: ["open_pdks 90e033ba34bd5ee3091c8ea0d61c04c5f038fd74"]

## Evidence

- [{"path": "console.log", "sha256": "3b139b278c9a6bb9db588b4f3c86ba0e58ad44504d9308e87364c2075909aab3", "bytes": 98148}, {"path": "dummy_fill_isolation.json", "sha256": "f75180c3d3ad06e79f2f2552e1136e3e4718db3541c1941e363751cc6da26fe8", "bytes": 5349}, {"path": "harness.log", "sha256": "e7eca6772ad09c634e930da7f4297c763d873ba1d8932437db524d3959172c77", "bytes": 3027}, {"path": "lvs_findings.txt", "sha256": "e5cddbefecfa8f6840364e83cd11ba10d224dfdb5ad54ebe14abf35640051a16", "bytes": 2462}, {"path": "lvs_open_control_summary.json", "sha256": "db5737fb10eb1b8df164c6fee413127e9e06639acf367d977fa13c5de3174fe1", "bytes": 543}, {"path": "lvs_summary.json", "sha256": "7438f52b8f40084f6c8f2b6d25b5cae27309a2fc7899057d41bda312a6602192", "bytes": 2076}, {"path": "phases.txt", "sha256": "a94746a5e26fe8820488104553aeba2c4e96e2a640446cc9e55345a4c7c932dd", "bytes": 901}, {"path": "rtl_unbound_macro_pins.json", "sha256": "03cf98b7bab67e8f641712c9a99afc264e08b51bd4bbe514b4a10ab7410aaa0c", "bytes": 1928}, {"path": "run.json", "sha256": "572acc1a761bf12fac013a50c3e92a149f42729f681e04b27bc90bf8e0623582", "bytes": 791}, {"path": "runset_manifest.json", "sha256": "fd352cd103222138f14a556fa5e1180e6b6754322c941c6a7bfe4c1d668e675d", "bytes": 3249}, {"path": "status.json", "sha256": "23c44a59dd09c45550379a89f3a51afeb2f2d2782897021d8e97f755a65c8107", "bytes": 530}, {"path": "stitch_manifest.json", "sha256": "769f111b453e5e530eef9ff76a97808fdbc08258b90109052cd06b7eccdd4865", "bytes": 79013}, {"path": "tools.json", "sha256": "c8862097bbfdec6f7dee747c72a0a03a5e4032ea48ee441fb4bb10db258bed59", "bytes": 703}, {"path": "whole_die_physical.json", "sha256": "8581a3b700c12971e6b99ca6f9b3c2e240f925321251cd456f139a443c8ab3a5", "bytes": 13973}]

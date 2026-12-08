# 20261208-192118-443c403-a4-signoff

**Status**: pass

## Created (UTC)

- "2026-12-08T19:21:18+00:00"

## Repo commit

- "443c40365ecd1c034c7767b4f5f19d6913098610"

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

- "eea83df2eb3ed4f4f6b295c41590295ce33ad53ebe03e25d87aecaf047f1f681"

## Job

- **group**: ws3-lvs-a4-signoff-32t
- **shard**: s00
- **state**: done
- **ok**: true
- **exit_code**: 0
- **failure_reason**: null
- **wall_seconds**: 7109
- **instance_type**: r7i.8xlarge
- **image_id**: EC2_IMAGE_1
- **retry_count**: 0
- **started_at**: 2026-12-08T17:22:03Z
- **outputs**:
  - **found**: ["lvs/out"]
  - **missing**: []

## Input

- **bytes**: 178879296
- **label**: a4-signoff
- **netlist**:
  - **bytes**: 11886052
  - **kind**: pnl
  - **sha256**: 7b5328a91c657539981e6772ce503a1be8b1000d8bb03f39d7ec7ee92a1ee703
- **sha256**: 46b909466ce211a3b8b1f3ce5208d7458e6a4b25005b8821e91abfa76dd4b5bf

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
  - **matched**: 249
  - **non_matching**: 0
  - **total**: 249
- **lvsdb_path**: /var/tmp/eda-job-ws3-lvs-a4-signoff-32t-s00/src/lvs/out/chip_top.lvsdb
- **lvsdb_sha256**: 8221ea6b16d7b5fe0eefbaec70fbd1340c6dc865fab742aafa7661fde8373105
- **matched**: true
- **non_matching_circuits**: []
- **overall_xref_status**: Match
- **top_tree_device_counts**:
  - **layout**:
    - **cap_mim_2f0ff**: 68
    - **cap_nmos_03v3**: 355
    - **cap_nmos_03v3_b**: 4
    - **cap_nmos_06v0**: 1434
    - **cap_nmos_06v0_b**: 1
    - **cap_pmos_03v3**: 321
    - **diode_dw2ps_06v0**: 1
    - **diode_nd2ps_06v0**: 10
    - **diode_pd2nw_06v0**: 271
    - **efuse**: 64
    - **nfet_03v3**: 2413
    - **nfet_05v0**: 259763
    - **nfet_06v0**: 3342
    - **nfet_06v0_dss**: 216
    - **nfet_06v0_nvt**: 12
    - **nfet_10v0_asym**: 481
    - **nplus_u**: 1
    - **npolyf_u**: 1
    - **pfet_03v3**: 2313
    - **pfet_05v0**: 260407
    - **pfet_06v0**: 3176
    - **pfet_06v0_dss**: 216
    - **pnp_05p00x05p00**: 3
    - **pplus_u**: 1
    - **ppolyf_u**: 137
    - **ppolyf_u_1k**: 30
    - **ppolyf_u_1k_6p0**: 7
    - **rm2**: 22
    - **rm3**: 1
    - **rm4**: 5
    - **tm11k**: 19
  - **layout_total**: 535095
  - **schematic**:
    - **cap_mim_2f0ff**: 68
    - **cap_nmos_03v3**: 355
    - **cap_nmos_03v3_b**: 4
    - **cap_nmos_06v0**: 1434
    - **cap_nmos_06v0_b**: 1
    - **cap_pmos_03v3**: 321
    - **diode_dw2ps_06v0**: 1
    - **diode_nd2ps_06v0**: 10
    - **diode_pd2nw_06v0**: 271
    - **efuse**: 64
    - **nfet_03v3**: 2413
    - **nfet_05v0**: 259763
    - **nfet_06v0**: 3342
    - **nfet_06v0_dss**: 216
    - **nfet_06v0_nvt**: 12
    - **nfet_10v0_asym**: 481
    - **nplus_u**: 1
    - **npolyf_u**: 1
    - **pfet_03v3**: 2313
    - **pfet_05v0**: 260407
    - **pfet_06v0**: 3176
    - **pfet_06v0_dss**: 216
    - **pnp_05p00x05p00**: 3
    - **pplus_u**: 1
    - **ppolyf_u**: 137
    - **ppolyf_u_1k**: 30
    - **ppolyf_u_1k_6p0**: 7
    - **rm2**: 22
    - **rm3**: 1
    - **rm4**: 5
    - **tm11k**: 19
  - **schematic_total**: 535095

## Open control

- **break_pin**: bidir[14].pad.PAD
- **fault_detected**: true
- **injected_fault_nets**: ["__OPEN_BIDIR_14__PAD_PAD"]
- **layout_top_net_count**: 19996
- **open_schematic_top_net_count**: 20061
- **open_spice_path**: /var/tmp/eda-job-ws3-lvs-a4-signoff-32t-s00/src/lvs/out/chip_top.open.spice
- **overall_matched**: false
- **pos_lvsdb_path**: /var/tmp/eda-job-ws3-lvs-a4-signoff-32t-s00/src/lvs/out/chip_top.lvsdb
- **positive_schematic_top_net_count**: 20060
- **top_circuit_status**: Skipped
- **top_unmatched_nets_sample**: []

## Runset

- **pdk_sources**: ["open_pdks 90e033ba34bd5ee3091c8ea0d61c04c5f038fd74"]

## Evidence

- [{"path": "console.log", "sha256": "1a827fd9cbc655d7180644bd099cefeaf0cf933539c145ddf5f958a511ed6f6e", "bytes": 98009}, {"path": "dummy_fill_isolation.json", "sha256": "e2944583728644179d1b6cb395bf721f5470924ee7bc1bcd6ab329aaa45b44b9", "bytes": 5380}, {"path": "harness.log", "sha256": "4c5cd7c57d5aca08d336a11deb51de34ff07f140762608161a3d5aa2e5a7ba21", "bytes": 3123}, {"path": "lvs_findings.txt", "sha256": "42d207265da96073d2f4de49bb90d5a16605dba41e5842784fc51e8451ecbfd7", "bytes": 2462}, {"path": "lvs_open_control_summary.json", "sha256": "1f7a3e10472dd3109e2055a860ee52e8e5f4e820f8b4ef76bdf3859ed16f4264", "bytes": 539}, {"path": "lvs_summary.json", "sha256": "b322d19ea1d4c39d4b7dffee1542ad88f109c7d1f6e70e502589c052457add4f", "bytes": 2076}, {"path": "phases.txt", "sha256": "526959fae4fe4f9d8001e64ecad4832f138a38b6283296ddf52551d35fe26325", "bytes": 901}, {"path": "rtl_unbound_macro_pins.json", "sha256": "03cf98b7bab67e8f641712c9a99afc264e08b51bd4bbe514b4a10ab7410aaa0c", "bytes": 1928}, {"path": "run.json", "sha256": "fc23a2adae840f0aa58ae33d4c933be17558f4e54a76fe81e42e876560676890", "bytes": 610}, {"path": "runset_manifest.json", "sha256": "01bab50b0c838c27a60d40c04104f96194bff8bf28b0b2208171fdb2d583d797", "bytes": 3243}, {"path": "status.json", "sha256": "7c9a87c45ec85b217583aad8c7133a68dfc2ed2ac8e49bd494b93da324da353c", "bytes": 528}, {"path": "stitch_manifest.json", "sha256": "36345dc7c33a19a6c956799be107a14a267c19213a281f442c42ca280e07cbad", "bytes": 78993}, {"path": "tools.json", "sha256": "c8862097bbfdec6f7dee747c72a0a03a5e4032ea48ee441fb4bb10db258bed59", "bytes": 703}, {"path": "whole_die_physical.json", "sha256": "979671865c0613a094fa4abe52724b5937a6c1c02847d54146133ec5a31cef5b", "bytes": 13969}]

# 20261214-190806-d069837-a5-signoff

**Status**: pass

## Created (UTC)

- "2026-12-14T19:08:06+00:00"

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

- "bcf064366f7baf215baaf0f35a3572ce766ffec88b2f25d76fa47f8461b9201e"

## Job

- **group**: ws3-precheck-20261214T175749Z
- **shard**: s00
- **state**: done
- **ok**: true
- **exit_code**: 0
- **failure_reason**: null
- **wall_seconds**: 4132
- **instance_type**: m6i.8xlarge
- **image_id**: EC2_IMAGE_1
- **retry_count**: 0
- **started_at**: 2026-12-14T17:58:49Z
- **outputs**:
  - **found**: ["precheck/out"]
  - **missing**: []

## Input

- **bytes**: 176755010
- **name**: a5-signoff.gds
- **sha256**: f1d4f6b426e7bc6a5405672cfde6ebf99c8ae6639cd295d82eecee54394c33ee

## Options

- **cob**: true
- **id**: FFFFFFFF
- **slot**: 1x1
- **threads**: 4
- **top**: chip_top
- **workers**: 8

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

## PDK revision observed

- ["open_pdks 90e033ba34bd5ee3091c8ea0d61c04c5f038fd74"]

## Metrics

- **klayout__antenna_error__count**: 0
- **klayout__density_error__count**: 0
- **klayout__drc_error__count**: 0
- **klayout__zero_area_polygons__count**: 0
- **magic__drc_error__count**: 0

## Wall seconds

- **check the PDK revision**: 0
- **fetch the PDK (open_pdks 90e033ba34bd5ee3091c8ea0d61c04c5f038fd74)**: 79
- **install nix 2.28.4**: 14
- **precheck a5-signoff.gds id=FFFFFFFF threads=4 workers=8 cob=1**: 4035
- **record the toolchain**: 3

## Image

- **base_ami**: EC2_IMAGE_2
- **built_at**: 2026-12-11T21:03:51Z
- **heavy_bytes**: 9759530831
- **issue**: 2am-3632
- **openems**:
  - **apt**: cmake=3.28.3-1build7 git=1:2.43.0-1ubuntu7.5 pkg-config=1.8.1-2build1 python3-dev=3.12.3-0ubuntu2.1 cython3=3.0.8-1ubuntu3 libhdf5-dev=1.10.10+repack-3.1ubuntu4 libvtk9-dev=9.1.0+really9.1.0+dfsg2-7.1build3 libboost-all-dev=1.83.0.1ubuntu2 libcgal-dev=5.6-1build3 libtinyxml-dev=2.6.2-6.1 bison=2:3.8.2+dfsg-1ubuntu0.24.04.1 flex=2.6.4-8.2build1 libreadline-dev=8.2-4build1
  - **consumer**: 2AMLogic/sg13g2-sat-rx@0f2d5aa540721bad773e45d2b2bd7f7a8c4186c7
  - **openems_project_commit**: ea3c012c688c9110973b2fdbf77b7b8aa09a099b
- **pdk**:
  - **bytes**: 2847000239
  - **gf180mcu_open_pdks**: f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7
  - **ihp_bytes**: 772208661
  - **ihp_open_pdk**: 0.3.0
  - **root_default**: /opt/pdk
  - **sky130_open_pdks**: f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7
  - **variants**: sky130A gf180mcuD ihp-sg13g2
- **pin_digest**: 47c3d107a417beff27327346a3d85ae7d7d046ddde2a7e4672d0ab9e36259b18
- **profile**: heavy
- **schema**: eda-batch-image/1
- **security**:
  - **awscli_botocore**: 1.43.62 /opt/aws-cli/lib/python3.12/site-packages/awscli/botocore/__init__.py
  - **awscli_certifi**: 2026.10.19
  - **awscli_pyvenv_cfg**: include-system-site-packages=false
  - **bundles**:
    - **awscli_botocore**:
      - **certs**: 120
      - **path**: /opt/aws-cli/lib/python3.12/site-packages/certifi/cacert.pem
      - **sha256**: 50f79f98dac192b20dbf73f35c56f0b0c557ab267ff5199d1117cc1180b70785
    - **eda_venv**:
      - **certs**: 120
      - **path**: /opt/eda/venv/lib/python3.12/site-packages/certifi/cacert.pem
      - **sha256**: 50f79f98dac192b20dbf73f35c56f0b0c557ab267ff5199d1117cc1180b70785
    - **system**:
      - **certs**: 112
      - **path**: /etc/ssl/certs/ca-certificates.crt
      - **sha256**: eef5c97caf4410d2ea59dd3ea34b80502950bedb765d58bf3a173772b90dca32
    - **system_python**:
      - **certs**: 112
      - **path**: /etc/ssl/certs/ca-certificates.crt
      - **sha256**: eef5c97caf4410d2ea59dd3ea34b80502950bedb765d58bf3a173772b90dca32
  - **ca_certificates**: 20261130ubuntu0.24.04.1
  - **distrusted_root**: emSign ECC Root CA - G3|AAA Certificate Services
  - **eda_certifi**: 2026.10.19
  - **libnss3**: 2:3.98-1ubuntu0.3
- **source_commit**: a51a75451510dc36d5b47db2fed95371984da6ed
- **tools**:
  - **awscli**: 1.46.3
  - **klayout**: 0.30.12-1
  - **klt**: 0.10.0
  - **klt_build**: 0.10.0
  - **magic**: 8.3.683
  - **magic_bytes**: 11144270
  - **netgen**: 1.5.133-1.2
  - **openems_prereq_bytes**: 2688036864
  - **openroad**: 26Q4-1310-g98c6045c72
  - **orfs_commit**: 7bf5a814e47c54ec6c64692b464d398184d99891
  - **python3_tk**: 3.12.3-0ubuntu1
  - **python3_tk_bytes**: 2506752
  - **sby**: v0.70
  - **tool_bytes**: 4209819730
  - **verification_apt_bytes**: 1022976
  - **yosys**: 0.68
  - **z3**: 4.8.12-3.1build1

## Run tag

- "RUN_2026-12-14_18-00-27"

## Golden mask

- **bytes**: 5014
- **commit**: 2b68a0be44a27d319cd87eb17259a815968503af
- **path**: assets/golden_masks/mask_1x1.gds
- **repo**: https://github.com/wafer-space/gf180mcu-precheck
- **sha256**: 77bbb647e191291255943cf343ef3b4a8c52e1b70cf3e34e631bd6a8bb188c66

## Pad mask

- **status**: pass
- **step**: KLayout.CheckPadMask
- **step_dir**: 04-klayout-checkpadmask

## Evidence

- [{"path": "console.log", "sha256": "8f194f78afd708bcd693c75c7e08b87cfa588b9bc32680087ad482ee41dbfc27", "bytes": 585781}, {"path": "flow/01-klayout-readlayout/config.json", "sha256": "5646bae469d0153d3ffee01a1ff41174c621c60c19a3e1b4e6576cef716a2d7d", "bytes": 11627}, {"path": "flow/01-klayout-readlayout/klayout-readlayout.log", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow/01-klayout-readlayout/klayout-readlayout.process_stats.json", "sha256": "642b81f687fc13c7d9cc7879f6e1f9494d66fc36073d9144dff2647c47f3c3c8", "bytes": 376}, {"path": "flow/01-klayout-readlayout/runtime.txt", "sha256": "0948cdb8da5e2442565309f448e24d30538832bacab0a4e4756c4812d4cd6fdd", "bytes": 12}, {"path": "flow/01-klayout-readlayout/state_in.json", "sha256": "8bbbb272fcbae1f9f875f02f7fae97bb73751ce58d1f651e21b7928aaf9cee9d", "bytes": 21}, {"path": "flow/01-klayout-readlayout/state_out.json", "sha256": "4991844b215c59cae3d9835f97d0f4ef93f7a96c267e55984ce910e9d4f25076", "bytes": 168}, {"path": "flow/02-klayout-checktoplevel/config.json", "sha256": "e965b5e9e06738f90822b8062e7192dc856761e488450ef14c0a0eb2376c9d88", "bytes": 11966}, {"path": "flow/02-klayout-checktoplevel/klayout-checktoplevel.log", "sha256": "e4808a8245692953a065dcc84e27535e35b4f0419c32ce1385e09a48375a31f7", "bytes": 183}, {"path": "flow/02-klayout-checktoplevel/klayout-checktoplevel.process_stats.json", "sha256": "a138a62aae6043699e37f00810f7a981910851d0fb3f2cff7e2c1d207d8e0796", "bytes": 376}, {"path": "flow/02-klayout-checktoplevel/runtime.txt", "sha256": "6934539f1b9c0dd6c661c4e4c642d2d6ab98b3245dea4aceb9f8e7dcb9009416", "bytes": 12}, {"path": "flow/02-klayout-checktoplevel/state_in.json", "sha256": "4991844b215c59cae3d9835f97d0f4ef93f7a96c267e55984ce910e9d4f25076", "bytes": 168}, {"path": "flow/02-klayout-checktoplevel/state_out.json", "sha256": "4991844b215c59cae3d9835f97d0f4ef93f7a96c267e55984ce910e9d4f25076", "bytes": 168}, {"path": "flow/03-klayout-checksize/config.json", "sha256": "60238dbc0576017f39f4a9c390695faee158507a955d6b019155a328f4fe1001", "bytes": 11574}, {"path": "flow/03-klayout-checksize/klayout-checksize.log", "sha256": "044bfe1854e73877262598d84a95b90f126f0377f375e28c96c221ce497e7154", "bytes": 170}, {"path": "flow/03-klayout-checksize/klayout-checksize.process_stats.json", "sha256": "d3ad02400c738b06857aaca43c84b0fc2e6165f5cdeb631ac82e0f1622f0e822", "bytes": 362}, {"path": "flow/03-klayout-checksize/runtime.txt", "sha256": "9d6d7525b01d742fc23acb738bfb9372d9cbf106df1e63d61bdff1871f72d1dc", "bytes": 12}, {"path": "flow/03-klayout-checksize/state_in.json", "sha256": "4991844b215c59cae3d9835f97d0f4ef93f7a96c267e55984ce910e9d4f25076", "bytes": 168}, {"path": "flow/03-klayout-checksize/state_out.json", "sha256": "4991844b215c59cae3d9835f97d0f4ef93f7a96c267e55984ce910e9d4f25076", "bytes": 168}, {"path": "flow/04-klayout-checkpadmask/config.json", "sha256": "81344e7cac05a16358a5451dee26e8daed2c43dc05dbb662417e9a608ffcfeab", "bytes": 11577}, {"path": "flow/04-klayout-checkpadmask/klayout-checkpadmask.log", "sha256": "ef2dea1290a4eb4acb959f770099de17f6c0f99c4fd67c4f3afb80937945edad", "bytes": 27}, {"path": "flow/04-klayout-checkpadmask/klayout-checkpadmask.process_stats.json", "sha256": "187d3be947d7bd3bc739f6a18da1b10b50b543f5f48be96b6699aa7681bd3791", "bytes": 374}, {"path": "flow/04-klayout-checkpadmask/runtime.txt", "sha256": "3ccff43effd0d05851b27a72a2283114e5204bea56451d1a3509e4267aeb7d82", "bytes": 12}, {"path": "flow/04-klayout-checkpadmask/state_in.json", "sha256": "4991844b215c59cae3d9835f97d0f4ef93f7a96c267e55984ce910e9d4f25076", "bytes": 168}, {"path": "flow/04-klayout-checkpadmask/state_out.json", "sha256": "4991844b215c59cae3d9835f97d0f4ef93f7a96c267e55984ce910e9d4f25076", "bytes": 168}, {"path": "flow/05-klayout-generateid/config.json", "sha256": "06a377b1d69f049ab258f21eae1515d04e48207b1c07aeeaa77911303adf9826", "bytes": 11575}, {"path": "flow/05-klayout-generateid/klayout-generateid.log", "sha256": "79fd3dc1f0c441ee253d170b1ec798196baf6ac31c67d0f95b98ab80a6da2824", "bytes": 1835}, {"path": "flow/05-klayout-generateid/klayout-generateid.process_stats.json", "sha256": "33d2774cc60ebf81a2cdfba1d26fde312b7adeeef24daf6cef006e4d9427a150", "bytes": 376}, {"path": "flow/05-klayout-generateid/runtime.txt", "sha256": "1cb8972ee2d5dbc1e57d15bf13d2117311ee0469c8a866d2aa81a467ff7c9fde", "bytes": 12}, {"path": "flow/05-klayout-generateid/state_in.json", "sha256": "4991844b215c59cae3d9835f97d0f4ef93f7a96c267e55984ce910e9d4f25076", "bytes": 168}, {"path": "flow/05-klayout-generateid/state_out.json", "sha256": "b5ae1eed1bceaa00be883ebeb96c31c83250da7cab4578cb8f1e29845c8c5563", "bytes": 168}, {"path": "flow/06-klayout-render/config.json", "sha256": "cdb0c1f30fcaa85c339444e06ac1fdb877c782614276e3b906d9853daf391bc5", "bytes": 12207}, {"path": "flow/06-klayout-render/klayout-render.log", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow/06-klayout-render/klayout-render.process_stats.json", "sha256": "0489e569732e13b074a45b5bbc8875b5ae0aa294c91eaf68bcced1ef291c2065", "bytes": 368}, {"path": "flow/06-klayout-render/runtime.txt", "sha256": "50458751f0c808de9313a5bea8c1e879cafba6c7af1eeec4076cc443236b81bb", "bytes": 12}, {"path": "flow/06-klayout-render/state_in.json", "sha256": "b5ae1eed1bceaa00be883ebeb96c31c83250da7cab4578cb8f1e29845c8c5563", "bytes": 168}, {"path": "flow/06-klayout-render/state_out.json", "sha256": "08e7424d3ab2f946979df90176e4f0f105fc748c34466bfad387127edbd2dd0e", "bytes": 314}, {"path": "flow/07-klayout-density/config.json", "sha256": "5829351c47b4def8fc879724359fbe0e5de8d1bfd2beb6ceb5350e4ed2540278", "bytes": 12290}, {"path": "flow/07-klayout-density/klayout-density.log", "sha256": "40479e8f9c08b8f3b7af52155ab6f4149402e9412264d699c32f101c1914faa4", "bytes": 11412}, {"path": "flow/07-klayout-density/klayout-density.process_stats.json", "sha256": "a198c6b8b954af09a0c62f1052abab3d8289b38b6a70780e4faeca2a9e1f1e07", "bytes": 368}, {"path": "flow/07-klayout-density/reports/density.klayout.json", "sha256": "985cc131e7b4867a77403682d07e0a7345570015cfe8f148b96a80c5d63912f4", "bytes": 35}, {"path": "flow/07-klayout-density/runtime.txt", "sha256": "9a86eb2129701efc0aa93a3627c7ec26a8c88b66d51dd47b1d7dcd995c58cf3e", "bytes": 12}, {"path": "flow/07-klayout-density/state_in.json", "sha256": "08e7424d3ab2f946979df90176e4f0f105fc748c34466bfad387127edbd2dd0e", "bytes": 314}, {"path": "flow/07-klayout-density/state_out.json", "sha256": "e2af0068359ef3bfa4f627c3560e668d2206aa567796fecba8aadafb4c3cef33", "bytes": 362}, {"path": "flow/07-klayout-density/xml_drc_report_to_json.log", "sha256": "3bcf612aebee78620e3adf6ce86d9bf59ea1b2cad857b6b43c50fe1262d405d0", "bytes": 45}, {"path": "flow/07-klayout-density/xml_drc_report_to_json.process_stats.json", "sha256": "4f8947ce99f411d499212c5e3a5c6cbe229c5d25d9919ebe1d8c932cd0b056d4", "bytes": 359}, {"path": "flow/08-checker-klayoutdensity/config.json", "sha256": "8d4725023d76b01fea63474b1d196a06844f3a0a40f3ace39f3941c0a4fb2eab", "bytes": 11550}, {"path": "flow/08-checker-klayoutdensity/runtime.txt", "sha256": "4e6d5685d00eae6d3785c34fef0d9816369fad1dd4bb97cf9b87eee9eb08aa4b", "bytes": 12}, {"path": "flow/08-checker-klayoutdensity/state_in.json", "sha256": "e2af0068359ef3bfa4f627c3560e668d2206aa567796fecba8aadafb4c3cef33", "bytes": 362}, {"path": "flow/08-checker-klayoutdensity/state_out.json", "sha256": "e2af0068359ef3bfa4f627c3560e668d2206aa567796fecba8aadafb4c3cef33", "bytes": 362}, {"path": "flow/09-klayout-zeroareapolygons/config.json", "sha256": "ecc01dad4c3bd66e42f07a815cbed839938b5cb4cc7158effadf3feaa461b904", "bytes": 11969}, {"path": "flow/09-klayout-zeroareapolygons/klayout-zeroareapolygons.log", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow/09-klayout-zeroareapolygons/klayout-zeroareapolygons.process_stats.json", "sha256": "cbbfba828c86e9fe426df3d04bedae1a9954a07a333a85c69a196caf16061b71", "bytes": 372}, {"path": "flow/09-klayout-zeroareapolygons/reports/density.klayout.json", "sha256": "69a4517ecb7f8437795635da6110895bf48a6135ed3506f1f3e3f14334764ce1", "bytes": 1607}, {"path": "flow/09-klayout-zeroareapolygons/runtime.txt", "sha256": "8b6df1d410ba94a028864339c084d359012e45cd42830abcb379d4f4edee02d1", "bytes": 12}, {"path": "flow/09-klayout-zeroareapolygons/state_in.json", "sha256": "e2af0068359ef3bfa4f627c3560e668d2206aa567796fecba8aadafb4c3cef33", "bytes": 362}, {"path": "flow/09-klayout-zeroareapolygons/state_out.json", "sha256": "9f21af1c5b7d40524059ce222a38e585632ed3b2a803a672e99104aaa38cc1ef", "bytes": 411}, {"path": "flow/09-klayout-zeroareapolygons/xml_drc_report_to_json.log", "sha256": "c053120105c6f8695d73d28e61f4c1686f5f4e77d76539794f37c740e982f319", "bytes": 50}, {"path": "flow/09-klayout-zeroareapolygons/xml_drc_report_to_json.process_stats.json", "sha256": "5b10ee14100b4e7e80aef111dd36a6593668585c96bf94d03e4446fa0aea0c9c", "bytes": 345}, {"path": "flow/10-checker-klayoutzeroareapolygons/config.json", "sha256": "604324b0e783f3c7a54d40c46d55e1cb24051145a3b7c508f3f2e5de2f4be06f", "bytes": 11570}, {"path": "flow/10-checker-klayoutzeroareapolygons/runtime.txt", "sha256": "4e6d5685d00eae6d3785c34fef0d9816369fad1dd4bb97cf9b87eee9eb08aa4b", "bytes": 12}, {"path": "flow/10-checker-klayoutzeroareapolygons/state_in.json", "sha256": "9f21af1c5b7d40524059ce222a38e585632ed3b2a803a672e99104aaa38cc1ef", "bytes": 411}, {"path": "flow/10-checker-klayoutzeroareapolygons/state_out.json", "sha256": "9f21af1c5b7d40524059ce222a38e585632ed3b2a803a672e99104aaa38cc1ef", "bytes": 411}, {"path": "flow/11-klayout-antenna/config.json", "sha256": "c11058bbf0e5c8a986f674f9934fb15f40c3628786d53af1966a0f8f3d347a20", "bytes": 12253}, {"path": "flow/11-klayout-antenna/klayout-antenna.log", "sha256": "f3150f0da0fcda6d754f89a11936bb21b5125bf58fe5391b69935a9eb93cfaf3", "bytes": 14217}, {"path": "flow/11-klayout-antenna/klayout-antenna.process_stats.json", "sha256": "cdaf144426e400a0b9f6280ac5353f40cea114678fbe6ebb3139194cf71fe135", "bytes": 370}, {"path": "flow/11-klayout-antenna/reports/antenna.klayout.json", "sha256": "5156c1f39453297d8adcc426452f701e40e506c505782d41e6ff98895fda04e2", "bytes": 659}, {"path": "flow/11-klayout-antenna/runtime.txt", "sha256": "7e2f8687020f2e53289a736e00dcc60add2238a19a090a00558b4137b7dc0981", "bytes": 12}, {"path": "flow/11-klayout-antenna/state_in.json", "sha256": "9f21af1c5b7d40524059ce222a38e585632ed3b2a803a672e99104aaa38cc1ef", "bytes": 411}, {"path": "flow/11-klayout-antenna/state_out.json", "sha256": "783b0c091c46918b73c7b16ae023b0d2114852728c7f47dd4cb46e7c2db87885", "bytes": 455}, {"path": "flow/11-klayout-antenna/xml_drc_report_to_json.log", "sha256": "26254726d4a247299fe7d8676612dc18541e96e27fed4de27f9c8eee8bc059cb", "bytes": 45}, {"path": "flow/11-klayout-antenna/xml_drc_report_to_json.process_stats.json", "sha256": "43fb8e8396a22a8e7dc3f18ee507596b09d0cfbc537dcd3c737ce79cc358380e", "bytes": 345}, {"path": "flow/12-checker-klayoutantenna/config.json", "sha256": "ef7b337d765940cd8d244d1135802374c8d53121535af09fcf0969e003bb4d2c", "bytes": 11550}, {"path": "flow/12-checker-klayoutantenna/runtime.txt", "sha256": "4e6d5685d00eae6d3785c34fef0d9816369fad1dd4bb97cf9b87eee9eb08aa4b", "bytes": 12}, {"path": "flow/12-checker-klayoutantenna/state_in.json", "sha256": "783b0c091c46918b73c7b16ae023b0d2114852728c7f47dd4cb46e7c2db87885", "bytes": 455}, {"path": "flow/12-checker-klayoutantenna/state_out.json", "sha256": "783b0c091c46918b73c7b16ae023b0d2114852728c7f47dd4cb46e7c2db87885", "bytes": 455}, {"path": "flow/13-magic-drc/config.json", "sha256": "50459381f7a0cdf94df7ff3013e5a62d6f269dede3ac5928bf4fff4abf2c9dbf", "bytes": 54582}, {"path": "flow/13-magic-drc/magic-drc.log", "sha256": "439d68eea73ad1e66c3c5d06de5164df94a8b9c62d6a46609665dd66f2ace631", "bytes": 193540}, {"path": "flow/13-magic-drc/magic-drc.process_stats.json", "sha256": "de2d1027bfbc16e4687cd6f0fc5e4adb6b6fff5b6ab9c93f7461a70473a74a22", "bytes": 368}, {"path": "flow/13-magic-drc/reports/drc.magic.rpt", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow/13-magic-drc/runtime.txt", "sha256": "a0de32d147e1931d15904f06301aca1536ae5b39c64c68186bf797c45d81fdde", "bytes": 12}, {"path": "flow/13-magic-drc/state_in.json", "sha256": "783b0c091c46918b73c7b16ae023b0d2114852728c7f47dd4cb46e7c2db87885", "bytes": 455}, {"path": "flow/13-magic-drc/state_out.json", "sha256": "9f526dd95391b2c352ff0a960a899f607939c3e7d09abab2e9b54522d1e404a0", "bytes": 493}, {"path": "flow/14-checker-magicdrc/config.json", "sha256": "e080f38b5a9f36b6a3b0837fbd3eb31009631ae080e6be81784949404fcc5bbf", "bytes": 11539}, {"path": "flow/14-checker-magicdrc/runtime.txt", "sha256": "9ad84bebefa7b9431be40a34856fcc6acfa1c62102890023e029fdf6451e6859", "bytes": 12}, {"path": "flow/14-checker-magicdrc/state_in.json", "sha256": "9f526dd95391b2c352ff0a960a899f607939c3e7d09abab2e9b54522d1e404a0", "bytes": 493}, {"path": "flow/14-checker-magicdrc/state_out.json", "sha256": "9f526dd95391b2c352ff0a960a899f607939c3e7d09abab2e9b54522d1e404a0", "bytes": 493}, {"path": "flow/15-klayout-drc/config.json", "sha256": "2d4415e18efd4ff0e2c768e137239b9f79adb3ea7280c5c1435e7744bbf230c9", "bytes": 12290}, {"path": "flow/15-klayout-drc/klayout-drc.log", "sha256": "2111aa18c54891be58f31f8a431941855a1d771c2ec6feacb53b5b6299fdd4d3", "bytes": 97346}, {"path": "flow/15-klayout-drc/klayout-drc.process_stats.json", "sha256": "6e2890e438befb2a2506fb5bce7356b38f4daa09076f69fa3bb75047e5ed3de3", "bytes": 369}, {"path": "flow/15-klayout-drc/reports/drc.klayout.json", "sha256": "97719bf1f96bd46068c3c493b192ad099fe4bdd49ce09d0f9d8bbaec6cac46d2", "bytes": 14310}, {"path": "flow/15-klayout-drc/runtime.txt", "sha256": "4357836f2cb36ecd2e57247a19925c8a6bfe36e169ad6bb33a84409c313b201e", "bytes": 12}, {"path": "flow/15-klayout-drc/state_in.json", "sha256": "9f526dd95391b2c352ff0a960a899f607939c3e7d09abab2e9b54522d1e404a0", "bytes": 493}, {"path": "flow/15-klayout-drc/state_out.json", "sha256": "df7cabc8bac366e936a30b3ae95f855c3202a67055cabbf3ec9562940e010246", "bytes": 533}, {"path": "flow/15-klayout-drc/xml_drc_report_to_json.log", "sha256": "d145c58244c876c4aca168707ecf2096ffe222eb25210e8ed44702961da6082a", "bytes": 41}, {"path": "flow/15-klayout-drc/xml_drc_report_to_json.process_stats.json", "sha256": "8f8680eda242e66c4b65eff64a61b6431fdb4062b4b8176be3ca109e8cff25a8", "bytes": 345}, {"path": "flow/16-checker-klayoutdrc/config.json", "sha256": "37c56ff0d3d06850cef60615e85439144ebef5969840a7565d4fc29ade710498", "bytes": 11542}, {"path": "flow/16-checker-klayoutdrc/runtime.txt", "sha256": "5dd108c20c1a7a6c4e3e775791ef6c39feb3e7d3e3b0bfea1d0d3b0ee8ff3cbe", "bytes": 12}, {"path": "flow/16-checker-klayoutdrc/state_in.json", "sha256": "df7cabc8bac366e936a30b3ae95f855c3202a67055cabbf3ec9562940e010246", "bytes": 533}, {"path": "flow/16-checker-klayoutdrc/state_out.json", "sha256": "df7cabc8bac366e936a30b3ae95f855c3202a67055cabbf3ec9562940e010246", "bytes": 533}, {"path": "flow/17-klayout-writelayout/config.json", "sha256": "df91c041a92f823021331738f538db67a9a3f230d8ce8730f5a0a2d695b37a8a", "bytes": 11543}, {"path": "flow/17-klayout-writelayout/runtime.txt", "sha256": "5dd108c20c1a7a6c4e3e775791ef6c39feb3e7d3e3b0bfea1d0d3b0ee8ff3cbe", "bytes": 12}, {"path": "flow/17-klayout-writelayout/state_in.json", "sha256": "df7cabc8bac366e936a30b3ae95f855c3202a67055cabbf3ec9562940e010246", "bytes": 533}, {"path": "flow/17-klayout-writelayout/state_out.json", "sha256": "df7cabc8bac366e936a30b3ae95f855c3202a67055cabbf3ec9562940e010246", "bytes": 533}, {"path": "flow/error.log", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow/final/metrics.json", "sha256": "6c3a79b2fcd586e74d2ec512994da1d45bf4b676331a2c46a96dbd2ad8c3fbab", "bytes": 197}, {"path": "flow/flow.log", "sha256": "89c4a313d6441d3650955bae68b1ca2e835faeca371e21f0d6069dd137c80e90", "bytes": 4913}, {"path": "flow/resolved.json", "sha256": "2ef44abb4751e006769a060213a056528cdb82a1468dd32c9f07131aff99ba0c", "bytes": 56711}, {"path": "flow/warning.log", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow-files.txt", "sha256": "c1c1e73084c82cd2661c23240f56fb1c2f8e524fbddce4ad2a876028b6c4df66", "bytes": 5862}, {"path": "harness.log", "sha256": "12a1571cdcfcecb53913dc0cd2050a6b6debb9d87a687f8a88c8753b7365254f", "bytes": 2353}, {"path": "phases.txt", "sha256": "e35acb94be65ecfc05775a041d1345cba33cb2bd7bffb528126eb17cdc49a559", "bytes": 406}, {"path": "precheck.json", "sha256": "ca9913fef8937dd46438134200f00005d87c35ef025485d2d751ed4375cde076", "bytes": 5554}, {"path": "run.json", "sha256": "019a280ee610d5a4984be321332c6c58da82647918bc2ae9db91c64299867de5", "bytes": 801}, {"path": "status.json", "sha256": "4f454d037c2430340254aed8c51b013dfbda5655ce0381c95c776a472f12cbbc", "bytes": 535}, {"path": "tools.json", "sha256": "c8862097bbfdec6f7dee747c72a0a03a5e4032ea48ee441fb4bb10db258bed59", "bytes": 703}]

# 20261208-090413-ba95574-owl-cob

**Status**: pass

## Created (UTC)

- "2026-12-08T09:04:13+00:00"

## Repo commit

- "ba95574bf44405db6fb795dffd100f8442fe27b6"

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

- "82c1cb692139accdcaedfea12fd2aa4e14470d0351477a6cdc312a980433cc36"

## Job

- **group**: ws3-precheck-20261208T065113Z
- **shard**: s00
- **state**: done
- **ok**: true
- **exit_code**: 0
- **failure_reason**: null
- **wall_seconds**: 7138
- **instance_type**: m7i.4xlarge
- **image_id**: EC2_IMAGE_1
- **retry_count**: 0
- **started_at**: 2026-12-08T07:04:48Z
- **outputs**:
  - **found**: ["precheck/out"]
  - **missing**: []

## Input

- **bytes**: 172000516
- **name**: owl-cob.gds
- **sha256**: df2d64a7b720e7e17b84e175a5985277e671d49348c3da2329de77a6bd503ce2

## Options

- **cob**: true
- **id**: FFFFFFFF
- **slot**: 1x1
- **threads**: 2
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
- **fetch the PDK (open_pdks 90e033ba34bd5ee3091c8ea0d61c04c5f038fd74)**: 65
- **install nix 2.28.4**: 11
- **precheck owl-cob.gds id=FFFFFFFF threads=2 workers=8 cob=1**: 7060
- **record the toolchain**: 2

## Image

- **base_ami**: EC2_IMAGE_2
- **built_at**: 2026-11-11T19:14:18Z
- **issue**: 2am-3632
- **pin_digest**: 82dfbbbf638f934eb74099e1faff5eeca4de66352daf4cf2f89229e9f18d829f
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
      - **certs**: 120
      - **path**: /etc/ssl/certs/ca-certificates.crt
      - **sha256**: e05a523d99de77c6b1f2c7b7c3af502c8378f29e6e8484358ec55f96b0972ad6
    - **system_python**:
      - **certs**: 120
      - **path**: /etc/ssl/certs/ca-certificates.crt
      - **sha256**: e05a523d99de77c6b1f2c7b7c3af502c8378f29e6e8484358ec55f96b0972ad6
  - **ca_certificates**: 20260816ubuntu0.24.04.2
  - **distrusted_root**: emSign ECC Root CA - G3|AAA Certificate Services
  - **eda_certifi**: 2026.10.19
  - **libnss3**: 2:3.98-1ubuntu0.3
- **source_commit**: 1329fd0b9
- **tools**:
  - **awscli**: 1.46.3
  - **klt**: 0.9.0
  - **klt_build**: 0.9.0
  - **openroad**: 26Q4-1310-g98c6045c72
  - **orfs_commit**: 7bf5a814e47c54ec6c64692b464d398184d99891
  - **sby**: v0.70
  - **tool_bytes**: 4209819730
  - **yosys**: 0.68
  - **z3**: 4.8.12-3.1build1

## Run tag

- "RUN_2026-12-08_07-06-07"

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

- [{"path": "console.log", "sha256": "9d9f318bea9b8fdf8e9d6cb8ea8b4637138f0624bddee70ecb170934e02fb4c2", "bytes": 492631}, {"path": "flow/01-klayout-readlayout/config.json", "sha256": "c93f2da1bb674f5f15266bdbac7aa583cf764812222cee38156223f7379cd0d1", "bytes": 11624}, {"path": "flow/01-klayout-readlayout/klayout-readlayout.log", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow/01-klayout-readlayout/klayout-readlayout.process_stats.json", "sha256": "b13450f30c9a94f93f2cbd9f23fffa7eda0dc92f327d11989dd65d87af7be1e3", "bytes": 376}, {"path": "flow/01-klayout-readlayout/runtime.txt", "sha256": "bab01d8b894fb877ea9e06fc35a3b14bd3c3f231e823b9bb3feae0019a46d370", "bytes": 12}, {"path": "flow/01-klayout-readlayout/state_in.json", "sha256": "8bbbb272fcbae1f9f875f02f7fae97bb73751ce58d1f651e21b7928aaf9cee9d", "bytes": 21}, {"path": "flow/01-klayout-readlayout/state_out.json", "sha256": "000d8331587d068a1f50a224d591d426ceccb90d20937c7a3d11dd9edef05f60", "bytes": 168}, {"path": "flow/02-klayout-checktoplevel/config.json", "sha256": "40de748edc0f1d7533f93b95dd65175ff4ce187f4c44c87cc99b7cd9b1f706d6", "bytes": 11966}, {"path": "flow/02-klayout-checktoplevel/klayout-checktoplevel.log", "sha256": "6720d8b44dd227b8b33d6bf2b6e646817cf091d6edb11f4660515a2cac98c5a3", "bytes": 183}, {"path": "flow/02-klayout-checktoplevel/klayout-checktoplevel.process_stats.json", "sha256": "1215b8bb61f839056c0db443544280fae8f0f180393011a5ddc6ad9b3cf94aed", "bytes": 376}, {"path": "flow/02-klayout-checktoplevel/runtime.txt", "sha256": "859126fd9893844c4269f17c17e9be42a4fd5cd04836bf9ade789abd8e629926", "bytes": 12}, {"path": "flow/02-klayout-checktoplevel/state_in.json", "sha256": "000d8331587d068a1f50a224d591d426ceccb90d20937c7a3d11dd9edef05f60", "bytes": 168}, {"path": "flow/02-klayout-checktoplevel/state_out.json", "sha256": "000d8331587d068a1f50a224d591d426ceccb90d20937c7a3d11dd9edef05f60", "bytes": 168}, {"path": "flow/03-klayout-checksize/config.json", "sha256": "19c2881b3f49e7bbd0a04062ff0a041903b07c1692169bc9255f04d694d57dec", "bytes": 11574}, {"path": "flow/03-klayout-checksize/klayout-checksize.log", "sha256": "044bfe1854e73877262598d84a95b90f126f0377f375e28c96c221ce497e7154", "bytes": 170}, {"path": "flow/03-klayout-checksize/klayout-checksize.process_stats.json", "sha256": "b9612713ee92a836bb469d40dee2e6551b7d975799f77dad984f0dbf245480f0", "bytes": 376}, {"path": "flow/03-klayout-checksize/runtime.txt", "sha256": "a7d5e75eeef47668b70d61732e30c2b079383768d8391579a9050550d4942317", "bytes": 12}, {"path": "flow/03-klayout-checksize/state_in.json", "sha256": "000d8331587d068a1f50a224d591d426ceccb90d20937c7a3d11dd9edef05f60", "bytes": 168}, {"path": "flow/03-klayout-checksize/state_out.json", "sha256": "000d8331587d068a1f50a224d591d426ceccb90d20937c7a3d11dd9edef05f60", "bytes": 168}, {"path": "flow/04-klayout-checkpadmask/config.json", "sha256": "d1f2e8481a328322bd3edfcbf52b487698c912f247898db6bc562a8c483c7bb8", "bytes": 11577}, {"path": "flow/04-klayout-checkpadmask/klayout-checkpadmask.log", "sha256": "ef2dea1290a4eb4acb959f770099de17f6c0f99c4fd67c4f3afb80937945edad", "bytes": 27}, {"path": "flow/04-klayout-checkpadmask/klayout-checkpadmask.process_stats.json", "sha256": "c14487cb93ce2c93c592a781301271cda19433047528fc5042ab717114354057", "bytes": 360}, {"path": "flow/04-klayout-checkpadmask/runtime.txt", "sha256": "3540094c4f8652fac47e839662473798cd103fcca016fc6ec070555e061e4012", "bytes": 12}, {"path": "flow/04-klayout-checkpadmask/state_in.json", "sha256": "000d8331587d068a1f50a224d591d426ceccb90d20937c7a3d11dd9edef05f60", "bytes": 168}, {"path": "flow/04-klayout-checkpadmask/state_out.json", "sha256": "000d8331587d068a1f50a224d591d426ceccb90d20937c7a3d11dd9edef05f60", "bytes": 168}, {"path": "flow/05-klayout-generateid/config.json", "sha256": "6c2f09362d64779b570bb3bb36645417ef3c370dcb3f61be88643f9c5c206047", "bytes": 11575}, {"path": "flow/05-klayout-generateid/klayout-generateid.log", "sha256": "79fd3dc1f0c441ee253d170b1ec798196baf6ac31c67d0f95b98ab80a6da2824", "bytes": 1835}, {"path": "flow/05-klayout-generateid/klayout-generateid.process_stats.json", "sha256": "321126bc3070c87ee282dc773a2219e38341c6436978aac074425a8b18d6b0e3", "bytes": 376}, {"path": "flow/05-klayout-generateid/runtime.txt", "sha256": "cede9b2ca4ad08d5a5c6ea9ed29bfa50dd06415a03d3538ff9fde48853f30b0b", "bytes": 12}, {"path": "flow/05-klayout-generateid/state_in.json", "sha256": "000d8331587d068a1f50a224d591d426ceccb90d20937c7a3d11dd9edef05f60", "bytes": 168}, {"path": "flow/05-klayout-generateid/state_out.json", "sha256": "1534b33c6559a3e2755fa4236e23e16e38888cb66837a5b77701faed9e3dd74b", "bytes": 168}, {"path": "flow/06-klayout-render/config.json", "sha256": "8fc3377245fe9a4f11be68acaa6ac59dc61f08638fcf0f2fa1d7452c45913857", "bytes": 12207}, {"path": "flow/06-klayout-render/klayout-render.log", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow/06-klayout-render/klayout-render.process_stats.json", "sha256": "19081b95b392502171d0b0fa7d7fea427575d26f256ba10fbd72e3ca12235486", "bytes": 368}, {"path": "flow/06-klayout-render/runtime.txt", "sha256": "3548c1774c9f8f4b7a9aa71894bcba20f494e6aac81a9c4d5f699809db47b333", "bytes": 12}, {"path": "flow/06-klayout-render/state_in.json", "sha256": "1534b33c6559a3e2755fa4236e23e16e38888cb66837a5b77701faed9e3dd74b", "bytes": 168}, {"path": "flow/06-klayout-render/state_out.json", "sha256": "31c55153a2263d7543c9b2503a4d87ef10f102b48b55c339fefe36d329cf8929", "bytes": 314}, {"path": "flow/07-klayout-density/config.json", "sha256": "73b624d061a507851d638404978fda2cc03e8d0818fe3d1539f84a5383451723", "bytes": 12290}, {"path": "flow/07-klayout-density/klayout-density.log", "sha256": "49ab953b9029a28b36e7fd66f88b33f2966f4868f127587c7bd435d129b186b2", "bytes": 11381}, {"path": "flow/07-klayout-density/klayout-density.process_stats.json", "sha256": "647d347885552b9e830c26c0d2c6640f8ffc66f581b5c40b634cda98e47cc9b3", "bytes": 367}, {"path": "flow/07-klayout-density/reports/density.klayout.json", "sha256": "985cc131e7b4867a77403682d07e0a7345570015cfe8f148b96a80c5d63912f4", "bytes": 35}, {"path": "flow/07-klayout-density/runtime.txt", "sha256": "bfe67d75fc1cd6f30751ff8516649b1e379491363d7ba00bd3aa660da65ee04f", "bytes": 12}, {"path": "flow/07-klayout-density/state_in.json", "sha256": "31c55153a2263d7543c9b2503a4d87ef10f102b48b55c339fefe36d329cf8929", "bytes": 314}, {"path": "flow/07-klayout-density/state_out.json", "sha256": "e1b90a0698b53999eed0c0a84e2199e5e824f5d15011dd9d81173e8f8105d8d1", "bytes": 362}, {"path": "flow/07-klayout-density/xml_drc_report_to_json.log", "sha256": "3bcf612aebee78620e3adf6ce86d9bf59ea1b2cad857b6b43c50fe1262d405d0", "bytes": 45}, {"path": "flow/07-klayout-density/xml_drc_report_to_json.process_stats.json", "sha256": "c0b639b022dc00a2000236ca869deb47e1c12e452e4719f8d3f0dd9d4124d1d5", "bytes": 371}, {"path": "flow/08-checker-klayoutdensity/config.json", "sha256": "596ca14e35dfbdf1b402c5e816ac8d28fd9c0fdf8a47e65eb31f42f2c22919f5", "bytes": 11550}, {"path": "flow/08-checker-klayoutdensity/runtime.txt", "sha256": "5dd108c20c1a7a6c4e3e775791ef6c39feb3e7d3e3b0bfea1d0d3b0ee8ff3cbe", "bytes": 12}, {"path": "flow/08-checker-klayoutdensity/state_in.json", "sha256": "e1b90a0698b53999eed0c0a84e2199e5e824f5d15011dd9d81173e8f8105d8d1", "bytes": 362}, {"path": "flow/08-checker-klayoutdensity/state_out.json", "sha256": "e1b90a0698b53999eed0c0a84e2199e5e824f5d15011dd9d81173e8f8105d8d1", "bytes": 362}, {"path": "flow/09-klayout-zeroareapolygons/config.json", "sha256": "2301e2809f0c70a10943b8f557294e9827733058fa72efc5436f34bfe85096c4", "bytes": 11969}, {"path": "flow/09-klayout-zeroareapolygons/klayout-zeroareapolygons.log", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow/09-klayout-zeroareapolygons/klayout-zeroareapolygons.process_stats.json", "sha256": "72982933684ccc9c46aab8733bcbda3ba706b05a1fb321426f8ca835b8a0cc44", "bytes": 371}, {"path": "flow/09-klayout-zeroareapolygons/reports/density.klayout.json", "sha256": "e5785bcc085ee8c69e5bec5639018ba844e387eb1b94de497ec40d66a2c00058", "bytes": 1087}, {"path": "flow/09-klayout-zeroareapolygons/runtime.txt", "sha256": "f87f050cbd1d67b1da3e99e732263f74d5fead31cfc28d6e5ca893ec521aba64", "bytes": 12}, {"path": "flow/09-klayout-zeroareapolygons/state_in.json", "sha256": "e1b90a0698b53999eed0c0a84e2199e5e824f5d15011dd9d81173e8f8105d8d1", "bytes": 362}, {"path": "flow/09-klayout-zeroareapolygons/state_out.json", "sha256": "c9c99e37c1e2054ac3224014cacf870e376b6e9880e70c7aa1df24df12c9b119", "bytes": 411}, {"path": "flow/09-klayout-zeroareapolygons/xml_drc_report_to_json.log", "sha256": "c053120105c6f8695d73d28e61f4c1686f5f4e77d76539794f37c740e982f319", "bytes": 50}, {"path": "flow/09-klayout-zeroareapolygons/xml_drc_report_to_json.process_stats.json", "sha256": "635edbd41ddc47ea92388aa8423652bd218701b39e12408da729d6564f6ddd94", "bytes": 372}, {"path": "flow/10-checker-klayoutzeroareapolygons/config.json", "sha256": "7505f81c0f2cec0ff276d6ae690b8c747d8350a3290370de953eb918cfa1b89a", "bytes": 11570}, {"path": "flow/10-checker-klayoutzeroareapolygons/runtime.txt", "sha256": "5dd108c20c1a7a6c4e3e775791ef6c39feb3e7d3e3b0bfea1d0d3b0ee8ff3cbe", "bytes": 12}, {"path": "flow/10-checker-klayoutzeroareapolygons/state_in.json", "sha256": "c9c99e37c1e2054ac3224014cacf870e376b6e9880e70c7aa1df24df12c9b119", "bytes": 411}, {"path": "flow/10-checker-klayoutzeroareapolygons/state_out.json", "sha256": "c9c99e37c1e2054ac3224014cacf870e376b6e9880e70c7aa1df24df12c9b119", "bytes": 411}, {"path": "flow/11-klayout-antenna/config.json", "sha256": "0b781d27f3e7e4b4f9f32e694c8e7edd493bc2830c0a32e2f6f0a21638bc06d3", "bytes": 12253}, {"path": "flow/11-klayout-antenna/klayout-antenna.log", "sha256": "f771ac4f738e1f364117100ef2423d0c4349e9632d4c2e5d81951a08ec1fd80c", "bytes": 14214}, {"path": "flow/11-klayout-antenna/klayout-antenna.process_stats.json", "sha256": "b994565ccbdaa654a9a02c55ca834491f01a5ebdbb2f7dd5ae0a1375f0f3bb1d", "bytes": 370}, {"path": "flow/11-klayout-antenna/reports/antenna.klayout.json", "sha256": "5156c1f39453297d8adcc426452f701e40e506c505782d41e6ff98895fda04e2", "bytes": 659}, {"path": "flow/11-klayout-antenna/runtime.txt", "sha256": "d2dd0e9fb467028cdedab6b01dd60f701dafb1253892829e8a98d0c2bae5e7f7", "bytes": 12}, {"path": "flow/11-klayout-antenna/state_in.json", "sha256": "c9c99e37c1e2054ac3224014cacf870e376b6e9880e70c7aa1df24df12c9b119", "bytes": 411}, {"path": "flow/11-klayout-antenna/state_out.json", "sha256": "f9bc3134bab6367bcfcd8e097ac27793a904fb86ce628b0170b7dcb7665ece64", "bytes": 455}, {"path": "flow/11-klayout-antenna/xml_drc_report_to_json.log", "sha256": "26254726d4a247299fe7d8676612dc18541e96e27fed4de27f9c8eee8bc059cb", "bytes": 45}, {"path": "flow/11-klayout-antenna/xml_drc_report_to_json.process_stats.json", "sha256": "ddfe69c9eb06c00d31ff2af4adb1c08a7a159a4dbabe40b6c755057fddb8dc2b", "bytes": 371}, {"path": "flow/12-checker-klayoutantenna/config.json", "sha256": "559c008c54683a58c5026b8885e7bec8158ae7d39ad9caf15231c67dad13e744", "bytes": 11550}, {"path": "flow/12-checker-klayoutantenna/runtime.txt", "sha256": "5dd108c20c1a7a6c4e3e775791ef6c39feb3e7d3e3b0bfea1d0d3b0ee8ff3cbe", "bytes": 12}, {"path": "flow/12-checker-klayoutantenna/state_in.json", "sha256": "f9bc3134bab6367bcfcd8e097ac27793a904fb86ce628b0170b7dcb7665ece64", "bytes": 455}, {"path": "flow/12-checker-klayoutantenna/state_out.json", "sha256": "f9bc3134bab6367bcfcd8e097ac27793a904fb86ce628b0170b7dcb7665ece64", "bytes": 455}, {"path": "flow/13-magic-drc/config.json", "sha256": "604e93b38d73f1ebb9977dba3351aad1b07d943435f49c8e81488e59c3d3996e", "bytes": 54582}, {"path": "flow/13-magic-drc/magic-drc.log", "sha256": "e39758760d75834643dff872e04a7b59678af110111c24f0ebe7b1d8bdfc9b46", "bytes": 128807}, {"path": "flow/13-magic-drc/magic-drc.process_stats.json", "sha256": "550e31b22988d11729e027134bd06518bb7aa812a8fbe49923b62633f621c092", "bytes": 368}, {"path": "flow/13-magic-drc/reports/drc.magic.rpt", "sha256": "62913411eff229e7d8ebb93848e518efe8a14975beb31ba0a19386d17a8fbff0", "bytes": 102}, {"path": "flow/13-magic-drc/runtime.txt", "sha256": "b30e6721bc560a9aac13c762ddbbf7aede0aa54e436fb61d98ac691d1cabbf92", "bytes": 12}, {"path": "flow/13-magic-drc/state_in.json", "sha256": "f9bc3134bab6367bcfcd8e097ac27793a904fb86ce628b0170b7dcb7665ece64", "bytes": 455}, {"path": "flow/13-magic-drc/state_out.json", "sha256": "c3969c7683e9c12f7a54f28ba46313357d30369da604d08ec98f61e1942333b4", "bytes": 493}, {"path": "flow/14-checker-magicdrc/config.json", "sha256": "247b85cbdb5d19b230f6dac3b0a77b55da80d7c91ea4b2e6ef28071568b2f248", "bytes": 11539}, {"path": "flow/14-checker-magicdrc/runtime.txt", "sha256": "5dd108c20c1a7a6c4e3e775791ef6c39feb3e7d3e3b0bfea1d0d3b0ee8ff3cbe", "bytes": 12}, {"path": "flow/14-checker-magicdrc/state_in.json", "sha256": "c3969c7683e9c12f7a54f28ba46313357d30369da604d08ec98f61e1942333b4", "bytes": 493}, {"path": "flow/14-checker-magicdrc/state_out.json", "sha256": "c3969c7683e9c12f7a54f28ba46313357d30369da604d08ec98f61e1942333b4", "bytes": 493}, {"path": "flow/15-klayout-drc/config.json", "sha256": "02b55b52347b9e6f7d93e6b2329efd38ee296600aa6dca626085e2d7ed931f7e", "bytes": 12290}, {"path": "flow/15-klayout-drc/klayout-drc.log", "sha256": "f2b18df2f6b6583ecd0d3bfa1bb3d5dcc8e15de1af3eb5cc2cb835e4852828a6", "bytes": 97316}, {"path": "flow/15-klayout-drc/klayout-drc.process_stats.json", "sha256": "ed7050e96569d55d49a1c23682eca815399d98658ce067f893925d2a1dd49c44", "bytes": 369}, {"path": "flow/15-klayout-drc/reports/drc.klayout.json", "sha256": "40788a11cb9cca600b9018ace365c93a7c23291fbd9d2c82b45331a12b4ba660", "bytes": 14310}, {"path": "flow/15-klayout-drc/runtime.txt", "sha256": "efad17e8082aee5b0273da5c81fa7cf5108c364b2b9c110943b799ce2611f94d", "bytes": 12}, {"path": "flow/15-klayout-drc/state_in.json", "sha256": "c3969c7683e9c12f7a54f28ba46313357d30369da604d08ec98f61e1942333b4", "bytes": 493}, {"path": "flow/15-klayout-drc/state_out.json", "sha256": "dab5107e94c3665e86167740d314a92afdddc99f6625c2a4a3966057e90d0d57", "bytes": 533}, {"path": "flow/15-klayout-drc/xml_drc_report_to_json.log", "sha256": "d145c58244c876c4aca168707ecf2096ffe222eb25210e8ed44702961da6082a", "bytes": 41}, {"path": "flow/15-klayout-drc/xml_drc_report_to_json.process_stats.json", "sha256": "6276a6da874f81a720c309aba2ca5ecab8dc418c71336ca068ac316b87b5c5bc", "bytes": 372}, {"path": "flow/16-checker-klayoutdrc/config.json", "sha256": "708fba142d5c74c1d137fbef73aa42d62a97070e16c7d74adbc9c078f49f0e16", "bytes": 11542}, {"path": "flow/16-checker-klayoutdrc/runtime.txt", "sha256": "5dd108c20c1a7a6c4e3e775791ef6c39feb3e7d3e3b0bfea1d0d3b0ee8ff3cbe", "bytes": 12}, {"path": "flow/16-checker-klayoutdrc/state_in.json", "sha256": "dab5107e94c3665e86167740d314a92afdddc99f6625c2a4a3966057e90d0d57", "bytes": 533}, {"path": "flow/16-checker-klayoutdrc/state_out.json", "sha256": "dab5107e94c3665e86167740d314a92afdddc99f6625c2a4a3966057e90d0d57", "bytes": 533}, {"path": "flow/17-klayout-writelayout/config.json", "sha256": "6d8e5a92548e01e14bbc80fb6bf97654dd87831c6fd43021c2488ff6e1f5f3b6", "bytes": 11543}, {"path": "flow/17-klayout-writelayout/runtime.txt", "sha256": "5dd108c20c1a7a6c4e3e775791ef6c39feb3e7d3e3b0bfea1d0d3b0ee8ff3cbe", "bytes": 12}, {"path": "flow/17-klayout-writelayout/state_in.json", "sha256": "dab5107e94c3665e86167740d314a92afdddc99f6625c2a4a3966057e90d0d57", "bytes": 533}, {"path": "flow/17-klayout-writelayout/state_out.json", "sha256": "dab5107e94c3665e86167740d314a92afdddc99f6625c2a4a3966057e90d0d57", "bytes": 533}, {"path": "flow/error.log", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow/final/metrics.json", "sha256": "6c3a79b2fcd586e74d2ec512994da1d45bf4b676331a2c46a96dbd2ad8c3fbab", "bytes": 197}, {"path": "flow/flow.log", "sha256": "3bc89af029c849a1d76454320017a787866abaa1e2efa627e98e8b742181a90d", "bytes": 4910}, {"path": "flow/resolved.json", "sha256": "bcd5f90dabdc04f4adccf5a4d267bf04da7f4758962a028a1f0d310d70528128", "bytes": 56708}, {"path": "flow/warning.log", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow-files.txt", "sha256": "1dfdf44f3a3e8951eaa74afe623da705246d8d0153f7124caf5d2bb3b4b81076", "bytes": 5912}, {"path": "harness.log", "sha256": "6df6516399bf0b17e174bd703f7f8e4aad70b49039c35c847aafa5798fef438b", "bytes": 2444}, {"path": "phases.txt", "sha256": "def8bc7a333814ceb8e9816c0930d14f12efccd6b292805731a718fa120ee230", "bytes": 403}, {"path": "precheck.json", "sha256": "7ed3830707580450502a2cb64f4db6aadc0cc089fcdb261eedd0b204bb2e38e3", "bytes": 4288}, {"path": "run.json", "sha256": "e0a289f60089e4541513093989d6fc52eaf5685cfb00c28668796434990db63d", "bytes": 620}, {"path": "status.json", "sha256": "a6c7b9434ecd53e99ff6e81eb874c23f812538da3604be894aa47f28c74b869e", "bytes": 533}, {"path": "tools.json", "sha256": "c8862097bbfdec6f7dee747c72a0a03a5e4032ea48ee441fb4bb10db258bed59", "bytes": 703}]

# 20261207-175132-9400ba6-template-cob

**Status**: pass

## Created (UTC)

- "2026-12-07T17:51:32+00:00"

## Repo commit

- "9400ba620d7c9a92a54248aca1d94d77811714bf"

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

- "188256ee2f673f46b5cfdc9c13e50b94dc56fcef9cfc10c6be3d7de770c41e5c"

## Job

- **group**: ws3-precheck-20261207T150901Z
- **shard**: s00
- **state**: done
- **ok**: true
- **exit_code**: 0
- **failure_reason**: null
- **wall_seconds**: 9061
- **instance_type**: r5.4xlarge
- **image_id**: EC2_IMAGE_1
- **retry_count**: 0
- **started_at**: 2026-12-07T15:19:45Z
- **outputs**:
  - **found**: ["precheck/out"]
  - **missing**: []

## Input

- **bytes**: 175951580
- **name**: template-cob.gds
- **sha256**: 2beb3e227ce4ab5b4ae9d10ac67f210f0276b0a979ccd0939ff2c36c61b8345d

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
- **fetch the PDK (open_pdks 90e033ba34bd5ee3091c8ea0d61c04c5f038fd74)**: 101
- **install nix 2.28.4**: 21
- **precheck template-cob.gds id=FFFFFFFF threads=2 workers=8 cob=1**: 8933
- **record the toolchain**: 5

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

- "RUN_2026-12-07_15-21-54"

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

- [{"path": "console.log", "sha256": "3649df0f0368d587abf167602cc1f3cc7211c6ca56b5d2b2ddf47fd5b7fa2b6a", "bytes": 612843}, {"path": "flow/01-klayout-readlayout/config.json", "sha256": "9260df7fc19c7ac71162cab2a6242902fba5ac2e279e1eb8fb6905683ebf87e7", "bytes": 11629}, {"path": "flow/01-klayout-readlayout/klayout-readlayout.log", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow/01-klayout-readlayout/klayout-readlayout.process_stats.json", "sha256": "307ec4221fedf951829a02bdb850e5fb8103101c3157c7ccbbc7a907d315f8d1", "bytes": 376}, {"path": "flow/01-klayout-readlayout/runtime.txt", "sha256": "41f4ef230600ba4aa931a47c36f09a5e7a129b952b9c53a52a0034b72e2e30a9", "bytes": 12}, {"path": "flow/01-klayout-readlayout/state_in.json", "sha256": "8bbbb272fcbae1f9f875f02f7fae97bb73751ce58d1f651e21b7928aaf9cee9d", "bytes": 21}, {"path": "flow/01-klayout-readlayout/state_out.json", "sha256": "eed275f5a6204e247af2921e2cb8b3c6230e7966de6b5dc0320dd0f18830807e", "bytes": 168}, {"path": "flow/02-klayout-checktoplevel/config.json", "sha256": "e7664f3f0f1a021d49ae263b664a58e680931e28a56fed300e8b29ab18919c62", "bytes": 11966}, {"path": "flow/02-klayout-checktoplevel/klayout-checktoplevel.log", "sha256": "16dd33b07fd7ca17b2da084ad0be7c7e019c5ae7f98ca8a4ba7fac2072496364", "bytes": 183}, {"path": "flow/02-klayout-checktoplevel/klayout-checktoplevel.process_stats.json", "sha256": "0ead722be898e4e80b9602d0f1e375a16541c3c9ff9525fb7685548b909dcb49", "bytes": 375}, {"path": "flow/02-klayout-checktoplevel/runtime.txt", "sha256": "ecc942a20876861932b4c7daf561c953e82631bd8bd075552d173c527008d2ae", "bytes": 12}, {"path": "flow/02-klayout-checktoplevel/state_in.json", "sha256": "eed275f5a6204e247af2921e2cb8b3c6230e7966de6b5dc0320dd0f18830807e", "bytes": 168}, {"path": "flow/02-klayout-checktoplevel/state_out.json", "sha256": "eed275f5a6204e247af2921e2cb8b3c6230e7966de6b5dc0320dd0f18830807e", "bytes": 168}, {"path": "flow/03-klayout-checksize/config.json", "sha256": "b2cb5d9c2ca96c451e6490c9dbee29d6dac98900bb016e0e662aca392f58ebd8", "bytes": 11574}, {"path": "flow/03-klayout-checksize/klayout-checksize.log", "sha256": "044bfe1854e73877262598d84a95b90f126f0377f375e28c96c221ce497e7154", "bytes": 170}, {"path": "flow/03-klayout-checksize/klayout-checksize.process_stats.json", "sha256": "812fda04a1236cabc5c1cb06d12515e3fb7fe594de9d320f5bc36b821a8908f6", "bytes": 376}, {"path": "flow/03-klayout-checksize/runtime.txt", "sha256": "712f2702f421aa03fc43699e8a4707a06e798a2e262163063d3af6591b3ab9e6", "bytes": 12}, {"path": "flow/03-klayout-checksize/state_in.json", "sha256": "eed275f5a6204e247af2921e2cb8b3c6230e7966de6b5dc0320dd0f18830807e", "bytes": 168}, {"path": "flow/03-klayout-checksize/state_out.json", "sha256": "eed275f5a6204e247af2921e2cb8b3c6230e7966de6b5dc0320dd0f18830807e", "bytes": 168}, {"path": "flow/04-klayout-checkpadmask/config.json", "sha256": "aa415b0134038d78489cef29cf3fb1ff7870a52e5dcfbec1fdab08efc4970a75", "bytes": 11577}, {"path": "flow/04-klayout-checkpadmask/klayout-checkpadmask.log", "sha256": "ef2dea1290a4eb4acb959f770099de17f6c0f99c4fd67c4f3afb80937945edad", "bytes": 27}, {"path": "flow/04-klayout-checkpadmask/klayout-checkpadmask.process_stats.json", "sha256": "5decbbe3bd08900d06deab979b54be2ee16cbb0a892d8d697ecbe1b75b10b799", "bytes": 374}, {"path": "flow/04-klayout-checkpadmask/runtime.txt", "sha256": "bc3ce087e79a0d708aa9db8e07eb79d293eacdc00b08b31cc605bfb2078aefcd", "bytes": 12}, {"path": "flow/04-klayout-checkpadmask/state_in.json", "sha256": "eed275f5a6204e247af2921e2cb8b3c6230e7966de6b5dc0320dd0f18830807e", "bytes": 168}, {"path": "flow/04-klayout-checkpadmask/state_out.json", "sha256": "eed275f5a6204e247af2921e2cb8b3c6230e7966de6b5dc0320dd0f18830807e", "bytes": 168}, {"path": "flow/05-klayout-generateid/config.json", "sha256": "c5bb99b0cd31213c63224b00aad7735143f8d5767ef50603486c17379f55c3bc", "bytes": 11575}, {"path": "flow/05-klayout-generateid/klayout-generateid.log", "sha256": "79fd3dc1f0c441ee253d170b1ec798196baf6ac31c67d0f95b98ab80a6da2824", "bytes": 1835}, {"path": "flow/05-klayout-generateid/klayout-generateid.process_stats.json", "sha256": "f07cd86952a6b191464c09aad90b2e677cafe6e87d7c48160608da3d56a10c68", "bytes": 376}, {"path": "flow/05-klayout-generateid/runtime.txt", "sha256": "6eff3e811650cdac3e6a0cf0978ce8897830e2c5ea0c05380237552145707579", "bytes": 12}, {"path": "flow/05-klayout-generateid/state_in.json", "sha256": "eed275f5a6204e247af2921e2cb8b3c6230e7966de6b5dc0320dd0f18830807e", "bytes": 168}, {"path": "flow/05-klayout-generateid/state_out.json", "sha256": "1a6ccab15b2c1248f8c94ece3c7e3dde5bb8051f3f39f9717c5e6eef8b3c63ad", "bytes": 168}, {"path": "flow/06-klayout-render/config.json", "sha256": "acc6e0525e4bebe8579f7107fea83760ed61cd7cee7d6029f10a364b6a6dd263", "bytes": 12207}, {"path": "flow/06-klayout-render/klayout-render.log", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow/06-klayout-render/klayout-render.process_stats.json", "sha256": "d696e3254670a36d949ca484b87c88523c2c6911e7c470d5701caf72a6728b18", "bytes": 368}, {"path": "flow/06-klayout-render/runtime.txt", "sha256": "188174d7711abab8990898cbd6512dbdd85db9ee0106bdd32f976cbf97c9f679", "bytes": 12}, {"path": "flow/06-klayout-render/state_in.json", "sha256": "1a6ccab15b2c1248f8c94ece3c7e3dde5bb8051f3f39f9717c5e6eef8b3c63ad", "bytes": 168}, {"path": "flow/06-klayout-render/state_out.json", "sha256": "49f3d3db922b4e4c8b69b911628d0898925a6d94ef45e9c0b882b9788a56a9dc", "bytes": 314}, {"path": "flow/07-klayout-density/config.json", "sha256": "4eaf55bf78c8618104352fb816a96fc54e830a8c9aa870e18643fd19e3ed3516", "bytes": 12290}, {"path": "flow/07-klayout-density/klayout-density.log", "sha256": "42bc513d7042a4468aa421d2634779eab79c34b1b54c72bff51aa4f30eafcba7", "bytes": 11395}, {"path": "flow/07-klayout-density/klayout-density.process_stats.json", "sha256": "03ea87ee03f747290a9d60d81731bb757c3c778a264bfeb7a36438bddd1252f6", "bytes": 370}, {"path": "flow/07-klayout-density/reports/density.klayout.json", "sha256": "985cc131e7b4867a77403682d07e0a7345570015cfe8f148b96a80c5d63912f4", "bytes": 35}, {"path": "flow/07-klayout-density/runtime.txt", "sha256": "f6ee2eb9cb62cb9a3ff1d1ff5e972995c9fd728606f73ee9025374a1a3b8e3b7", "bytes": 12}, {"path": "flow/07-klayout-density/state_in.json", "sha256": "49f3d3db922b4e4c8b69b911628d0898925a6d94ef45e9c0b882b9788a56a9dc", "bytes": 314}, {"path": "flow/07-klayout-density/state_out.json", "sha256": "a7cbe84318773b631520d0d870afe4bbc761c4f4621b456015276e32eea3b6dd", "bytes": 362}, {"path": "flow/07-klayout-density/xml_drc_report_to_json.log", "sha256": "3bcf612aebee78620e3adf6ce86d9bf59ea1b2cad857b6b43c50fe1262d405d0", "bytes": 45}, {"path": "flow/07-klayout-density/xml_drc_report_to_json.process_stats.json", "sha256": "40807595cf8da9c3a214379309cb0df8c6e5ca1cc520ae05a58ec9fbb7b6a577", "bytes": 347}, {"path": "flow/08-checker-klayoutdensity/config.json", "sha256": "7200c5b058b4fd60a7de88a9525db3c4caf0b44c06d0ce313aefdedd9f4a6219", "bytes": 11550}, {"path": "flow/08-checker-klayoutdensity/runtime.txt", "sha256": "4e6d5685d00eae6d3785c34fef0d9816369fad1dd4bb97cf9b87eee9eb08aa4b", "bytes": 12}, {"path": "flow/08-checker-klayoutdensity/state_in.json", "sha256": "a7cbe84318773b631520d0d870afe4bbc761c4f4621b456015276e32eea3b6dd", "bytes": 362}, {"path": "flow/08-checker-klayoutdensity/state_out.json", "sha256": "a7cbe84318773b631520d0d870afe4bbc761c4f4621b456015276e32eea3b6dd", "bytes": 362}, {"path": "flow/09-klayout-zeroareapolygons/config.json", "sha256": "64950a0c0e0cc2d3ba113f8bbec639c8c387c9c6d0f0b336b56b37b88e4453b4", "bytes": 11969}, {"path": "flow/09-klayout-zeroareapolygons/klayout-zeroareapolygons.log", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow/09-klayout-zeroareapolygons/klayout-zeroareapolygons.process_stats.json", "sha256": "2a312c9b2e2c1ea6c5ea664ada9455fd2c0e5c107c5527689082189c677aaf5b", "bytes": 372}, {"path": "flow/09-klayout-zeroareapolygons/reports/density.klayout.json", "sha256": "45261a8ec3df2dad42023a02d517139237992f26f9a1991c400bb4a3fc778f98", "bytes": 1113}, {"path": "flow/09-klayout-zeroareapolygons/runtime.txt", "sha256": "1f03ae9bb2de0ee73c6bbea4b29ee64e1fe402f6326f3394263de3797d07ec7b", "bytes": 12}, {"path": "flow/09-klayout-zeroareapolygons/state_in.json", "sha256": "a7cbe84318773b631520d0d870afe4bbc761c4f4621b456015276e32eea3b6dd", "bytes": 362}, {"path": "flow/09-klayout-zeroareapolygons/state_out.json", "sha256": "e51db9d3e97500b3af994a4d6c0e4161bde8ed7ff43ea3d030c0bced129b4219", "bytes": 411}, {"path": "flow/09-klayout-zeroareapolygons/xml_drc_report_to_json.log", "sha256": "c053120105c6f8695d73d28e61f4c1686f5f4e77d76539794f37c740e982f319", "bytes": 50}, {"path": "flow/09-klayout-zeroareapolygons/xml_drc_report_to_json.process_stats.json", "sha256": "bfad44abdea3f57d9c8cf23fbecaa6ef3e2b9508541d6b156491ca65a9396042", "bytes": 346}, {"path": "flow/10-checker-klayoutzeroareapolygons/config.json", "sha256": "fee2a96ecf326ac6daafb6a95c799d89fc11a2046cc859aa538fc2845acabe0a", "bytes": 11570}, {"path": "flow/10-checker-klayoutzeroareapolygons/runtime.txt", "sha256": "4e6d5685d00eae6d3785c34fef0d9816369fad1dd4bb97cf9b87eee9eb08aa4b", "bytes": 12}, {"path": "flow/10-checker-klayoutzeroareapolygons/state_in.json", "sha256": "e51db9d3e97500b3af994a4d6c0e4161bde8ed7ff43ea3d030c0bced129b4219", "bytes": 411}, {"path": "flow/10-checker-klayoutzeroareapolygons/state_out.json", "sha256": "e51db9d3e97500b3af994a4d6c0e4161bde8ed7ff43ea3d030c0bced129b4219", "bytes": 411}, {"path": "flow/11-klayout-antenna/config.json", "sha256": "4211c7bc783ad0e643da36116698ece8ff467361628e45e47be2fef9a65ad664", "bytes": 12253}, {"path": "flow/11-klayout-antenna/klayout-antenna.log", "sha256": "68c55c0d5c7a06c7bd53ee4321d8b3a37a35e26e55eb5a9d0c84b2b185b1dc68", "bytes": 14222}, {"path": "flow/11-klayout-antenna/klayout-antenna.process_stats.json", "sha256": "20939541df5b4cbeb694cac8a4e2ba6ea358f58a6746cde7686d41b8abec26e6", "bytes": 369}, {"path": "flow/11-klayout-antenna/reports/antenna.klayout.json", "sha256": "5156c1f39453297d8adcc426452f701e40e506c505782d41e6ff98895fda04e2", "bytes": 659}, {"path": "flow/11-klayout-antenna/runtime.txt", "sha256": "e25b44430dda1aae64bf04a31e6de91d47f7e32d36da5249a83a94da6e3b737f", "bytes": 12}, {"path": "flow/11-klayout-antenna/state_in.json", "sha256": "e51db9d3e97500b3af994a4d6c0e4161bde8ed7ff43ea3d030c0bced129b4219", "bytes": 411}, {"path": "flow/11-klayout-antenna/state_out.json", "sha256": "a8ae3bd2c264efaf3c5501d11444af3af4109307ac17fe3c8ab1d2adb2f1468b", "bytes": 455}, {"path": "flow/11-klayout-antenna/xml_drc_report_to_json.log", "sha256": "26254726d4a247299fe7d8676612dc18541e96e27fed4de27f9c8eee8bc059cb", "bytes": 45}, {"path": "flow/11-klayout-antenna/xml_drc_report_to_json.process_stats.json", "sha256": "0401aab1fcfb1945e87022fb52423107c80c8de175f4a9154f869ba175273767", "bytes": 345}, {"path": "flow/12-checker-klayoutantenna/config.json", "sha256": "46a736a134c3ce5ee0d7435208fb9db85b146293233610f0f347a69ab85305a3", "bytes": 11550}, {"path": "flow/12-checker-klayoutantenna/runtime.txt", "sha256": "4e6d5685d00eae6d3785c34fef0d9816369fad1dd4bb97cf9b87eee9eb08aa4b", "bytes": 12}, {"path": "flow/12-checker-klayoutantenna/state_in.json", "sha256": "a8ae3bd2c264efaf3c5501d11444af3af4109307ac17fe3c8ab1d2adb2f1468b", "bytes": 455}, {"path": "flow/12-checker-klayoutantenna/state_out.json", "sha256": "a8ae3bd2c264efaf3c5501d11444af3af4109307ac17fe3c8ab1d2adb2f1468b", "bytes": 455}, {"path": "flow/13-magic-drc/config.json", "sha256": "339a62ea94e99e1026fea40c23a864583d1a2c397b998452ba571cdef9bce536", "bytes": 54582}, {"path": "flow/13-magic-drc/magic-drc.log", "sha256": "6c7ab8543864666ea1014571ed8cc6f07654b98f90bf4328c2f59b61563583c8", "bytes": 202206}, {"path": "flow/13-magic-drc/magic-drc.process_stats.json", "sha256": "fba1c68e7de22c5cf41f33e7bb819f3a881c49ece086487bf52d30f9e6d9d6a8", "bytes": 368}, {"path": "flow/13-magic-drc/reports/drc.magic.rpt", "sha256": "62913411eff229e7d8ebb93848e518efe8a14975beb31ba0a19386d17a8fbff0", "bytes": 102}, {"path": "flow/13-magic-drc/runtime.txt", "sha256": "9bff8607ff5fb91ec69579c70d897646bc6993afb403e19516bc9abbad7f05a1", "bytes": 12}, {"path": "flow/13-magic-drc/state_in.json", "sha256": "a8ae3bd2c264efaf3c5501d11444af3af4109307ac17fe3c8ab1d2adb2f1468b", "bytes": 455}, {"path": "flow/13-magic-drc/state_out.json", "sha256": "761ae65988dceed98675c3b27b40a9bd6630e5a82e1d3809a2f9e72b56ba19fc", "bytes": 493}, {"path": "flow/14-checker-magicdrc/config.json", "sha256": "d169bbb65d8978d2f3ebd2bcd460b9e5d6b4db0a74c6902d41dcd9880fe8c184", "bytes": 11539}, {"path": "flow/14-checker-magicdrc/runtime.txt", "sha256": "4e6d5685d00eae6d3785c34fef0d9816369fad1dd4bb97cf9b87eee9eb08aa4b", "bytes": 12}, {"path": "flow/14-checker-magicdrc/state_in.json", "sha256": "761ae65988dceed98675c3b27b40a9bd6630e5a82e1d3809a2f9e72b56ba19fc", "bytes": 493}, {"path": "flow/14-checker-magicdrc/state_out.json", "sha256": "761ae65988dceed98675c3b27b40a9bd6630e5a82e1d3809a2f9e72b56ba19fc", "bytes": 493}, {"path": "flow/15-klayout-drc/config.json", "sha256": "f653fed2e0e0bd03893d7f76f96ed2625921bb81e9beafc790a818a07b9b4199", "bytes": 12290}, {"path": "flow/15-klayout-drc/klayout-drc.log", "sha256": "5b5690babbf1f01d3b42bc6398dbf22e714efff3a702f9cc2eec8ed96a8a71fd", "bytes": 97324}, {"path": "flow/15-klayout-drc/klayout-drc.process_stats.json", "sha256": "7a4ed89b8adffad9104c13ff63f172adb0ffdbc4f9b343bd011d25ee322c3b7d", "bytes": 369}, {"path": "flow/15-klayout-drc/reports/drc.klayout.json", "sha256": "567deefa81ce0a49f5882b542948f9588547e3555a5714530d4b083952a33cf1", "bytes": 14310}, {"path": "flow/15-klayout-drc/runtime.txt", "sha256": "13af9d19479283071c2f04ff0facdf78b85ce32134cd36d4c6d7a7b95460441e", "bytes": 12}, {"path": "flow/15-klayout-drc/state_in.json", "sha256": "761ae65988dceed98675c3b27b40a9bd6630e5a82e1d3809a2f9e72b56ba19fc", "bytes": 493}, {"path": "flow/15-klayout-drc/state_out.json", "sha256": "f453c2f9d46ce01b734e24caf9ee5f27e72b9a95044b1e36b7a762318420e84b", "bytes": 533}, {"path": "flow/15-klayout-drc/xml_drc_report_to_json.log", "sha256": "d145c58244c876c4aca168707ecf2096ffe222eb25210e8ed44702961da6082a", "bytes": 41}, {"path": "flow/15-klayout-drc/xml_drc_report_to_json.process_stats.json", "sha256": "f1dfe647cf1243346cf870821f58d6071c3ce9fada9d840377295bee9415b92a", "bytes": 347}, {"path": "flow/16-checker-klayoutdrc/config.json", "sha256": "bee3e5964fe6d8b1d438b8d1825dbbc1b2fe003c5d1cf79ea9d1692385900cf7", "bytes": 11542}, {"path": "flow/16-checker-klayoutdrc/runtime.txt", "sha256": "4e6d5685d00eae6d3785c34fef0d9816369fad1dd4bb97cf9b87eee9eb08aa4b", "bytes": 12}, {"path": "flow/16-checker-klayoutdrc/state_in.json", "sha256": "f453c2f9d46ce01b734e24caf9ee5f27e72b9a95044b1e36b7a762318420e84b", "bytes": 533}, {"path": "flow/16-checker-klayoutdrc/state_out.json", "sha256": "f453c2f9d46ce01b734e24caf9ee5f27e72b9a95044b1e36b7a762318420e84b", "bytes": 533}, {"path": "flow/17-klayout-writelayout/config.json", "sha256": "f51c7c53f0c41a61fba8a890b46f2735fb9041f3545266015bd40f5efc724e79", "bytes": 11543}, {"path": "flow/17-klayout-writelayout/runtime.txt", "sha256": "5dd108c20c1a7a6c4e3e775791ef6c39feb3e7d3e3b0bfea1d0d3b0ee8ff3cbe", "bytes": 12}, {"path": "flow/17-klayout-writelayout/state_in.json", "sha256": "f453c2f9d46ce01b734e24caf9ee5f27e72b9a95044b1e36b7a762318420e84b", "bytes": 533}, {"path": "flow/17-klayout-writelayout/state_out.json", "sha256": "f453c2f9d46ce01b734e24caf9ee5f27e72b9a95044b1e36b7a762318420e84b", "bytes": 533}, {"path": "flow/error.log", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow/final/metrics.json", "sha256": "6c3a79b2fcd586e74d2ec512994da1d45bf4b676331a2c46a96dbd2ad8c3fbab", "bytes": 197}, {"path": "flow/flow.log", "sha256": "07465ea85d80f42a20df9c8bdd65c5d6126e8557842ac78c051259e063955d79", "bytes": 4915}, {"path": "flow/resolved.json", "sha256": "b34f7fc45af7390b0f20ada5e89874d6d2f0c35fe3ed560ebdac3c05e8e94927", "bytes": 56713}, {"path": "flow/warning.log", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow-files.txt", "sha256": "eb219ebe8bd2f91ad63f86b3ad3edd1efcfa31df474b2e0c8bb8b1f74c8e9f32", "bytes": 5912}, {"path": "harness.log", "sha256": "f889118c0d8332ce0f14f55dd8b2bce63d460be3dfc21deaf8353da819690bdd", "bytes": 2449}, {"path": "phases.txt", "sha256": "c3887b78b88a007e7bb1d0cee3c81f072e977f04fbb46724a4221a70fb445762", "bytes": 408}, {"path": "precheck.json", "sha256": "dd8b8e67df5ebfffc3835146d30e84027d150358785e88d20a903e972eb081f9", "bytes": 4299}, {"path": "run.json", "sha256": "aac2b66429b82bf20967f44e6fa5482c4b7c22fd1ed742b1bf302343203db071", "bytes": 619}, {"path": "status.json", "sha256": "714709cfe5beb1a76e02892fa2719012cfeb819b46a64f33788f51f711d4c9ea", "bytes": 532}, {"path": "tools.json", "sha256": "c8862097bbfdec6f7dee747c72a0a03a5e4032ea48ee441fb4bb10db258bed59", "bytes": 703}]

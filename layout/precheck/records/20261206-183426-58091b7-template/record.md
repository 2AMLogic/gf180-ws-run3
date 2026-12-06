# 20261206-183426-58091b7-template

**Status**: pass

## Created (UTC)

- "2026-12-06T18:34:26+00:00"

## Repo commit

- "58091b75df482cf0c719786917d765283d8411ab"

## Pins

- **klt_install**: git+https://github.com/2AMLogic/klayout-tools@7ccd868794371c038f08a74a40a7c06de809e774
- **klt_required_commands**: ["stats", "cells", "artifact"]
- **klt_last_verified_commit**: 7ccd868794371c038f08a74a40a7c06de809e774
- **klayout_package_min**: 0.30
- **die**:
  - **top**: chip_top
  - **slot**: 1x1
  - **width_um**: 3932
  - **height_um**: 5122
  - **dbu_um**: 0.001
- **wafer_space**:
  - **pdk**:
    - **name**: gf180mcuD
    - **open_pdks_commit**: 90e033ba34bd5ee3091c8ea0d61c04c5f038fd74
    - **delivered_by**: ciel
  - **template**:
    - **repo**: https://github.com/wafer-space/gf180mcu-project-template
    - **commit**: 64eb55cdb1455d970d25f417206f8b1a102a71e8
    - **target**: librelane-condensed
    - **slot**: 1x1
    - **scl**: gf180mcu_fd_sc_mcu7t5v0
    - **pad**: gf180mcu_fd_io
    - **sram**: gf180mcu_fd_ip_sram
  - **precheck**:
    - **repo**: https://github.com/wafer-space/gf180mcu-precheck
    - **commit**: 2b68a0be44a27d319cd87eb17259a815968503af
- **nix**:
  - **version**: 2.28.4
  - **url**: https://releases.nixos.org/nix/nix-2.28.4/nix-2.28.4-x86_64-linux.tar.xz
  - **sha256**: 06016b9166b4461c331969df803d86a0f9781d783c443adfd2067560c8a2bab5

## Source tarball SHA-256

- "c096a6c004f42dcde5298a1356ae2b82bf16677cc4f14058379b0680b1890e6d"

## Job

- **group**: ws3-precheck-template-20261206a
- **shard**: s00
- **state**: done
- **ok**: true
- **exit_code**: 0
- **failure_reason**: null
- **wall_seconds**: 7132
- **instance_type**: m6i.4xlarge
- **image_id**: EC2_IMAGE_1
- **retry_count**: 1
- **started_at**: 2026-12-06T16:31:32Z
- **outputs**:
  - **found**: ["precheck/out"]
  - **missing**: []

## Input

- **bytes**: 175951580
- **name**: template.gds
- **sha256**: 2beb3e227ce4ab5b4ae9d10ac67f210f0276b0a979ccd0939ff2c36c61b8345d

## Options

- **cob**: false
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
- **fetch the PDK (open_pdks 90e033ba34bd5ee3091c8ea0d61c04c5f038fd74)**: 76
- **install nix 2.28.4**: 14
- **precheck template.gds id=FFFFFFFF threads=2 workers=8 cob=0**: 7039
- **record the toolchain**: 3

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

- "RUN_2026-12-06_16-33-06"

## Evidence

- [{"path": "console.log", "sha256": "146e5c76f287c72e06c67dd597f344a44f19cc1576f1286dfbd50d352fcdf734", "bytes": 611790}, {"path": "flow/01-klayout-readlayout/config.json", "sha256": "576eff3809bc594746682bb633e3245cf8cafc3ba53bf5f66a68a5d83c085fe9", "bytes": 11713}, {"path": "flow/01-klayout-readlayout/klayout-readlayout.log", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow/01-klayout-readlayout/klayout-readlayout.process_stats.json", "sha256": "868eb40d31bbe6edef53a61ddaa17d6bba4e79194b8ec8036ee6868d38cdfdc8", "bytes": 376}, {"path": "flow/01-klayout-readlayout/runtime.txt", "sha256": "d8d5e569ce8c64a75070a65c7e4e47a2f2db5b6e5ddb841936c27449ebd20ed8", "bytes": 12}, {"path": "flow/01-klayout-readlayout/state_in.json", "sha256": "8bbbb272fcbae1f9f875f02f7fae97bb73751ce58d1f651e21b7928aaf9cee9d", "bytes": 21}, {"path": "flow/01-klayout-readlayout/state_out.json", "sha256": "eb6e648673f77abe44fb9e15e12b135ec3eb9c13d8d96bc9a3d9dfc7e94b3354", "bytes": 170}, {"path": "flow/02-klayout-checktoplevel/config.json", "sha256": "f06f5fb9d24571a1ed3bb465d9920a788f5c5ca3c9f8c38916ece59d0530c6fc", "bytes": 12058}, {"path": "flow/02-klayout-checktoplevel/klayout-checktoplevel.log", "sha256": "083d5b12e3596bc41a4bbc5364c1a478734e605c28e7bdc3cae6e752c7b924f7", "bytes": 185}, {"path": "flow/02-klayout-checktoplevel/klayout-checktoplevel.process_stats.json", "sha256": "d755ccf6bb71684d5d359743b768b27483551a43b8093af4d2f7337661ce724c", "bytes": 376}, {"path": "flow/02-klayout-checktoplevel/runtime.txt", "sha256": "2f9380580ce796b815c8906cb770936aca60240503c0a94d8bc511a8ad886fa2", "bytes": 12}, {"path": "flow/02-klayout-checktoplevel/state_in.json", "sha256": "eb6e648673f77abe44fb9e15e12b135ec3eb9c13d8d96bc9a3d9dfc7e94b3354", "bytes": 170}, {"path": "flow/02-klayout-checktoplevel/state_out.json", "sha256": "eb6e648673f77abe44fb9e15e12b135ec3eb9c13d8d96bc9a3d9dfc7e94b3354", "bytes": 170}, {"path": "flow/03-klayout-checksize/config.json", "sha256": "b07994002a6f7d7899431e840cdfcf1552a62edfc9fcb8571bfc9b9420368bf5", "bytes": 11661}, {"path": "flow/03-klayout-checksize/klayout-checksize.log", "sha256": "044bfe1854e73877262598d84a95b90f126f0377f375e28c96c221ce497e7154", "bytes": 170}, {"path": "flow/03-klayout-checksize/klayout-checksize.process_stats.json", "sha256": "7a9f4f0e9a1da09dcaf4beec2b5de3ccee3192b9c790f47340a99fc49d8e4151", "bytes": 376}, {"path": "flow/03-klayout-checksize/runtime.txt", "sha256": "a83cb2fac732ad304886cf186e93273ce80c99c35a0ed03be59eb6da3bcc1e52", "bytes": 12}, {"path": "flow/03-klayout-checksize/state_in.json", "sha256": "eb6e648673f77abe44fb9e15e12b135ec3eb9c13d8d96bc9a3d9dfc7e94b3354", "bytes": 170}, {"path": "flow/03-klayout-checksize/state_out.json", "sha256": "eb6e648673f77abe44fb9e15e12b135ec3eb9c13d8d96bc9a3d9dfc7e94b3354", "bytes": 170}, {"path": "flow/04-klayout-generateid/config.json", "sha256": "2a784b49c5ca666e7a557172614af3ae8c1c0e9d85c0acffe810c4512f1076d4", "bytes": 11662}, {"path": "flow/04-klayout-generateid/klayout-generateid.log", "sha256": "79fd3dc1f0c441ee253d170b1ec798196baf6ac31c67d0f95b98ab80a6da2824", "bytes": 1835}, {"path": "flow/04-klayout-generateid/klayout-generateid.process_stats.json", "sha256": "4f794e41fb82ec79a7df2d35931b8f9bac1eec88f79f9b2633ccbd669c5aa3df", "bytes": 376}, {"path": "flow/04-klayout-generateid/runtime.txt", "sha256": "eea81b9c7c266f769fc29af02593cbf5c4c7750b3badef4863ff67ec69184424", "bytes": 12}, {"path": "flow/04-klayout-generateid/state_in.json", "sha256": "eb6e648673f77abe44fb9e15e12b135ec3eb9c13d8d96bc9a3d9dfc7e94b3354", "bytes": 170}, {"path": "flow/04-klayout-generateid/state_out.json", "sha256": "f9dd4c9227d3372f2dbdfc0e5717a6226deaa83bac406c0d9c89ed9dd7d5e1b6", "bytes": 170}, {"path": "flow/05-klayout-render/config.json", "sha256": "d94a574ec4346f2a562a309bb3412a3eb5d0126019b8e399be161f786c480dad", "bytes": 12299}, {"path": "flow/05-klayout-render/klayout-render.log", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow/05-klayout-render/klayout-render.process_stats.json", "sha256": "91ca2ebaa0d1d9b6327738afad58843aa08e44d5383f3f4510324d15d8bf53fe", "bytes": 368}, {"path": "flow/05-klayout-render/runtime.txt", "sha256": "e362e6f5353431be03a5b77ac9ebc889527b6b443e7a5f46444e8f224d47552c", "bytes": 12}, {"path": "flow/05-klayout-render/state_in.json", "sha256": "f9dd4c9227d3372f2dbdfc0e5717a6226deaa83bac406c0d9c89ed9dd7d5e1b6", "bytes": 170}, {"path": "flow/05-klayout-render/state_out.json", "sha256": "7b3aafd5afea28cb822483d5bb708eee8c31dbd861844c5dc6c9958aca4cb2ea", "bytes": 318}, {"path": "flow/06-klayout-density/config.json", "sha256": "3cbd56d7c96ad1497f71bae386e4a5a47831d61942c9f22f187128d71d9c12c5", "bytes": 12384}, {"path": "flow/06-klayout-density/klayout-density.log", "sha256": "9407ed3521643fe040c3fe03609f06bf447c7c6642e3cbf65abb096b3d0fdadd", "bytes": 11400}, {"path": "flow/06-klayout-density/klayout-density.process_stats.json", "sha256": "df501ac16b14261ebce6ac4014610160e1326e98e8c63504f910a680b30bffe1", "bytes": 369}, {"path": "flow/06-klayout-density/reports/density.klayout.json", "sha256": "985cc131e7b4867a77403682d07e0a7345570015cfe8f148b96a80c5d63912f4", "bytes": 35}, {"path": "flow/06-klayout-density/runtime.txt", "sha256": "728d67d847cad2bd3a69aebacce646bc79dcf7b9587c10364d0fc5cf081b0394", "bytes": 12}, {"path": "flow/06-klayout-density/state_in.json", "sha256": "7b3aafd5afea28cb822483d5bb708eee8c31dbd861844c5dc6c9958aca4cb2ea", "bytes": 318}, {"path": "flow/06-klayout-density/state_out.json", "sha256": "83215f72bd323dfd3568b53052004212a0735c3421348e336212c2a924ab60d7", "bytes": 366}, {"path": "flow/06-klayout-density/xml_drc_report_to_json.log", "sha256": "3bcf612aebee78620e3adf6ce86d9bf59ea1b2cad857b6b43c50fe1262d405d0", "bytes": 45}, {"path": "flow/06-klayout-density/xml_drc_report_to_json.process_stats.json", "sha256": "2ea580df0b8132249d2d43d6cfce00d45316757722695fe1caeb0b6ee4401f0e", "bytes": 346}, {"path": "flow/07-checker-klayoutdensity/config.json", "sha256": "1fb321a429eaf8c127d8c742397d11a37bc70fbb7512673619a21e049e348583", "bytes": 11636}, {"path": "flow/07-checker-klayoutdensity/runtime.txt", "sha256": "5dd108c20c1a7a6c4e3e775791ef6c39feb3e7d3e3b0bfea1d0d3b0ee8ff3cbe", "bytes": 12}, {"path": "flow/07-checker-klayoutdensity/state_in.json", "sha256": "83215f72bd323dfd3568b53052004212a0735c3421348e336212c2a924ab60d7", "bytes": 366}, {"path": "flow/07-checker-klayoutdensity/state_out.json", "sha256": "83215f72bd323dfd3568b53052004212a0735c3421348e336212c2a924ab60d7", "bytes": 366}, {"path": "flow/08-klayout-zeroareapolygons/config.json", "sha256": "0fd02654f76880508c8718bcb9c91657f48fa7a585a88d9e4d5471bc8693f85b", "bytes": 12061}, {"path": "flow/08-klayout-zeroareapolygons/klayout-zeroareapolygons.log", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow/08-klayout-zeroareapolygons/klayout-zeroareapolygons.process_stats.json", "sha256": "9ab7f457b1531c07929595098b5e703a24a0ba2c54f7712ce527bc4829d57210", "bytes": 371}, {"path": "flow/08-klayout-zeroareapolygons/reports/density.klayout.json", "sha256": "45261a8ec3df2dad42023a02d517139237992f26f9a1991c400bb4a3fc778f98", "bytes": 1113}, {"path": "flow/08-klayout-zeroareapolygons/runtime.txt", "sha256": "5b5f130f3303121bbe753f43bee56faf8c85e6e25a3a626e2b5541490072cdbc", "bytes": 12}, {"path": "flow/08-klayout-zeroareapolygons/state_in.json", "sha256": "83215f72bd323dfd3568b53052004212a0735c3421348e336212c2a924ab60d7", "bytes": 366}, {"path": "flow/08-klayout-zeroareapolygons/state_out.json", "sha256": "da3cab7adfbdba297b35280d83df2c874e13cea47d818fc34a2d77cf643bf59d", "bytes": 415}, {"path": "flow/08-klayout-zeroareapolygons/xml_drc_report_to_json.log", "sha256": "c053120105c6f8695d73d28e61f4c1686f5f4e77d76539794f37c740e982f319", "bytes": 50}, {"path": "flow/08-klayout-zeroareapolygons/xml_drc_report_to_json.process_stats.json", "sha256": "e682be2a447bfee4b95b9661aadf66977d4aac18ce8deeef69ccc42622239245", "bytes": 359}, {"path": "flow/09-checker-klayoutzeroareapolygons/config.json", "sha256": "3445ca32d74365603c3477cada5aa1b25b9f782391e6ef6cc19ddccb971512c2", "bytes": 11656}, {"path": "flow/09-checker-klayoutzeroareapolygons/runtime.txt", "sha256": "5dd108c20c1a7a6c4e3e775791ef6c39feb3e7d3e3b0bfea1d0d3b0ee8ff3cbe", "bytes": 12}, {"path": "flow/09-checker-klayoutzeroareapolygons/state_in.json", "sha256": "da3cab7adfbdba297b35280d83df2c874e13cea47d818fc34a2d77cf643bf59d", "bytes": 415}, {"path": "flow/09-checker-klayoutzeroareapolygons/state_out.json", "sha256": "da3cab7adfbdba297b35280d83df2c874e13cea47d818fc34a2d77cf643bf59d", "bytes": 415}, {"path": "flow/10-klayout-antenna/config.json", "sha256": "c629ca22d8361ee9378a977a3850b60d6c1aca3fabb6f22ad60d0e127db50f31", "bytes": 12347}, {"path": "flow/10-klayout-antenna/klayout-antenna.log", "sha256": "1376809e889ee173bc82ee5a556fd55a1617f24f4b66911a8fc23328d51f6418", "bytes": 14228}, {"path": "flow/10-klayout-antenna/klayout-antenna.process_stats.json", "sha256": "e1d745ef86711dcb5c586369cee7076a7de2eeb54b5d281b48f886cdc173c83f", "bytes": 370}, {"path": "flow/10-klayout-antenna/reports/antenna.klayout.json", "sha256": "5156c1f39453297d8adcc426452f701e40e506c505782d41e6ff98895fda04e2", "bytes": 659}, {"path": "flow/10-klayout-antenna/runtime.txt", "sha256": "656ced4315d83fbba1af860fa17c0c97323d83fcc5190f2ac95d790414837c89", "bytes": 12}, {"path": "flow/10-klayout-antenna/state_in.json", "sha256": "da3cab7adfbdba297b35280d83df2c874e13cea47d818fc34a2d77cf643bf59d", "bytes": 415}, {"path": "flow/10-klayout-antenna/state_out.json", "sha256": "93d8e10602ec612547f133265a5ad4f2c63e76a117f75d2c49f6781b40a664e3", "bytes": 459}, {"path": "flow/10-klayout-antenna/xml_drc_report_to_json.log", "sha256": "26254726d4a247299fe7d8676612dc18541e96e27fed4de27f9c8eee8bc059cb", "bytes": 45}, {"path": "flow/10-klayout-antenna/xml_drc_report_to_json.process_stats.json", "sha256": "3ec75023e56a1056fee7a974e45df58c610ca4e46a94ac5360bc24765b1e3cc8", "bytes": 346}, {"path": "flow/11-checker-klayoutantenna/config.json", "sha256": "a9376110ee311bdfbd37077708d43b1f6c0131dc240f41cfcc2a17ba5e21ee93", "bytes": 11636}, {"path": "flow/11-checker-klayoutantenna/runtime.txt", "sha256": "5dd108c20c1a7a6c4e3e775791ef6c39feb3e7d3e3b0bfea1d0d3b0ee8ff3cbe", "bytes": 12}, {"path": "flow/11-checker-klayoutantenna/state_in.json", "sha256": "93d8e10602ec612547f133265a5ad4f2c63e76a117f75d2c49f6781b40a664e3", "bytes": 459}, {"path": "flow/11-checker-klayoutantenna/state_out.json", "sha256": "93d8e10602ec612547f133265a5ad4f2c63e76a117f75d2c49f6781b40a664e3", "bytes": 459}, {"path": "flow/12-magic-drc/config.json", "sha256": "a0e540eb64cc437669cdaa37bf073c51e4642b310a5b16d244e7d0faffde6905", "bytes": 55132}, {"path": "flow/12-magic-drc/magic-drc.log", "sha256": "24bcdb2a5a29460cb8f6efdb45da3babefe92de1a05a7cf43398f0984693410b", "bytes": 202210}, {"path": "flow/12-magic-drc/magic-drc.process_stats.json", "sha256": "d1b1d1740bb53ef2e8f3c1abd29a61ff7666b31b20cc927421036ca070d7aff5", "bytes": 368}, {"path": "flow/12-magic-drc/reports/drc.magic.rpt", "sha256": "62913411eff229e7d8ebb93848e518efe8a14975beb31ba0a19386d17a8fbff0", "bytes": 102}, {"path": "flow/12-magic-drc/runtime.txt", "sha256": "a756816d56f05fe4d3f1bd119d67ec9699166b79812c6577bd425bcd36608a71", "bytes": 12}, {"path": "flow/12-magic-drc/state_in.json", "sha256": "93d8e10602ec612547f133265a5ad4f2c63e76a117f75d2c49f6781b40a664e3", "bytes": 459}, {"path": "flow/12-magic-drc/state_out.json", "sha256": "a2d7178582f1ba0b8a3c08ad2ec6f586680577bff01796792f30647a4926d880", "bytes": 497}, {"path": "flow/13-checker-magicdrc/config.json", "sha256": "57ab3909c565722286abed6c4dc3b5bf5c0b6891cd3b8e554e01b3238c63553f", "bytes": 11625}, {"path": "flow/13-checker-magicdrc/runtime.txt", "sha256": "5dd108c20c1a7a6c4e3e775791ef6c39feb3e7d3e3b0bfea1d0d3b0ee8ff3cbe", "bytes": 12}, {"path": "flow/13-checker-magicdrc/state_in.json", "sha256": "a2d7178582f1ba0b8a3c08ad2ec6f586680577bff01796792f30647a4926d880", "bytes": 497}, {"path": "flow/13-checker-magicdrc/state_out.json", "sha256": "a2d7178582f1ba0b8a3c08ad2ec6f586680577bff01796792f30647a4926d880", "bytes": 497}, {"path": "flow/14-klayout-drc/config.json", "sha256": "3b2d3f9ce6d17cd22ac2520a5b756311c916625dbde2edacf8e18d9c426d97be", "bytes": 12384}, {"path": "flow/14-klayout-drc/klayout-drc.log", "sha256": "a39a327bb0a4373523a3e9da99c5859aa8c9c1d8f6069532187cb46facbc917d", "bytes": 97332}, {"path": "flow/14-klayout-drc/klayout-drc.process_stats.json", "sha256": "f4381e72e3d4848552a126c511c54acacff68c6a26a21ab757bcc9543aa09da2", "bytes": 369}, {"path": "flow/14-klayout-drc/reports/drc.klayout.json", "sha256": "06291ba84c5d0a803b6fa047deac75e8b1520543f66ae229e782eb9c9e3b2ad2", "bytes": 14310}, {"path": "flow/14-klayout-drc/runtime.txt", "sha256": "05ba80db691ced118ecb63bfd604e48f3767baa4ce9bd195209cfc683aaa9875", "bytes": 12}, {"path": "flow/14-klayout-drc/state_in.json", "sha256": "a2d7178582f1ba0b8a3c08ad2ec6f586680577bff01796792f30647a4926d880", "bytes": 497}, {"path": "flow/14-klayout-drc/state_out.json", "sha256": "94b21685654e74bf0944b6e81d1fe809e690f5fa6616fa849c38d24332a5bce8", "bytes": 537}, {"path": "flow/14-klayout-drc/xml_drc_report_to_json.log", "sha256": "d145c58244c876c4aca168707ecf2096ffe222eb25210e8ed44702961da6082a", "bytes": 41}, {"path": "flow/14-klayout-drc/xml_drc_report_to_json.process_stats.json", "sha256": "68fb41aced89305bb1f640f51a1c081e845e20a3239a11fa0a4081e24421d398", "bytes": 345}, {"path": "flow/15-checker-klayoutdrc/config.json", "sha256": "577f33433fc4c6a7ce187f952a580fc703d27eae658d19aeaa3b04f74c8b1748", "bytes": 11628}, {"path": "flow/15-checker-klayoutdrc/runtime.txt", "sha256": "4e6d5685d00eae6d3785c34fef0d9816369fad1dd4bb97cf9b87eee9eb08aa4b", "bytes": 12}, {"path": "flow/15-checker-klayoutdrc/state_in.json", "sha256": "94b21685654e74bf0944b6e81d1fe809e690f5fa6616fa849c38d24332a5bce8", "bytes": 537}, {"path": "flow/15-checker-klayoutdrc/state_out.json", "sha256": "94b21685654e74bf0944b6e81d1fe809e690f5fa6616fa849c38d24332a5bce8", "bytes": 537}, {"path": "flow/16-klayout-writelayout/config.json", "sha256": "20d4371386a2afdbe5e083c34dae638f3e825f82144f8cbb5d8e3fb8315c3320", "bytes": 11629}, {"path": "flow/16-klayout-writelayout/runtime.txt", "sha256": "5dd108c20c1a7a6c4e3e775791ef6c39feb3e7d3e3b0bfea1d0d3b0ee8ff3cbe", "bytes": 12}, {"path": "flow/16-klayout-writelayout/state_in.json", "sha256": "94b21685654e74bf0944b6e81d1fe809e690f5fa6616fa849c38d24332a5bce8", "bytes": 537}, {"path": "flow/16-klayout-writelayout/state_out.json", "sha256": "94b21685654e74bf0944b6e81d1fe809e690f5fa6616fa849c38d24332a5bce8", "bytes": 537}, {"path": "flow/error.log", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow/final/metrics.json", "sha256": "6c3a79b2fcd586e74d2ec512994da1d45bf4b676331a2c46a96dbd2ad8c3fbab", "bytes": 197}, {"path": "flow/flow.log", "sha256": "321c076245e507beeb9d506fd5aa0977ad9d3a47d586e5545db6bb5d6b00e1a9", "bytes": 4607}, {"path": "flow/resolved.json", "sha256": "f06aa48b4d9d78a3f68d07c99457f778cc6c7dbd195922fb9356f7d217698968", "bytes": 57274}, {"path": "flow/warning.log", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow-files.txt", "sha256": "654d39d52f467c3f8cb3bd209bbc318c560d3e60dfbd6313479bd9afcf196d96", "bytes": 5534}, {"path": "harness.log", "sha256": "59e5dfc1989918dd264682c9e91a98e8d08eb54fd0bfd362c9c0188999e43b91", "bytes": 2362}, {"path": "phases.txt", "sha256": "0f9452fa0d5d514b5310d5c44f844ad6008a2326f740882fad79a0a19a2bfdff", "bytes": 404}, {"path": "precheck.json", "sha256": "60376c1db44d94c9010ba741cab08774b6eb009286b11361e1e2a1257bd9566b", "bytes": 3876}, {"path": "run.json", "sha256": "e43107768a8afc79f2f6f355772d583489682027e4e837bd2ae1cb45f0225fa4", "bytes": 620}, {"path": "status.json", "sha256": "72730582c6b8187af728b8eaf2d17e1ff6a3279d2fa2c0c9c0198e390c396409", "bytes": 535}, {"path": "tools.json", "sha256": "c8862097bbfdec6f7dee747c72a0a03a5e4032ea48ee441fb4bb10db258bed59", "bytes": 703}]

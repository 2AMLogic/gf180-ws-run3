# 20261209-060940-75081fb-a4-r6c-signoff

**Status**: pass

## Created (UTC)

- "2026-12-09T06:09:40+00:00"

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

- "f206c6e825285097de980eead0be533fa9e44ef7c4f60dd950f26c36affb366d"

## Job

- **group**: ws3-precheck-a4-r6c-od-signoff
- **shard**: s00
- **state**: done
- **ok**: true
- **exit_code**: 0
- **failure_reason**: null
- **wall_seconds**: 5114
- **instance_type**: m6i.4xlarge
- **image_id**: EC2_IMAGE_1
- **retry_count**: 0
- **started_at**: 2026-12-09T03:14:38Z
- **outputs**:
  - **found**: ["precheck/out"]
  - **missing**: []

## Input

- **bytes**: 176755904
- **name**: a4-r6c-signoff.gds
- **sha256**: 1561ab983c514b9caa65d13031cb937a4540d6fc0da2222d516bc80f53fc0451

## Options

- **cob**: true
- **id**: FFFFFFFF
- **slot**: 1x1
- **threads**: 4
- **top**: chip_top
- **workers**: 4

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
- **fetch the PDK (open_pdks 90e033ba34bd5ee3091c8ea0d61c04c5f038fd74)**: 82
- **install nix 2.28.4**: 15
- **precheck a4-r6c-signoff.gds id=FFFFFFFF threads=4 workers=4 cob=1**: 5014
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

- "RUN_2026-12-09_03-16-19"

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

- [{"path": "console.log", "sha256": "4570a27b55b6f57e338f696ad87a4f3ed962ac5bacf122d03591a8dd51fdda5f", "bytes": 585788}, {"path": "flow/01-klayout-readlayout/config.json", "sha256": "17f994c4d92eb60a572afeb42267ae7005b1ac2826baa6a287034f4eafd996cd", "bytes": 11675}, {"path": "flow/01-klayout-readlayout/klayout-readlayout.log", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow/01-klayout-readlayout/klayout-readlayout.process_stats.json", "sha256": "28121b44f71814ab63ac825f603eb60096e5c3b70b2bdb31560aae29df9543b3", "bytes": 376}, {"path": "flow/01-klayout-readlayout/runtime.txt", "sha256": "1dd72698bb35f9e00445f7c3e3c5b5dcbfb5a3a41c9fa8296006c918cf1e83d7", "bytes": 12}, {"path": "flow/01-klayout-readlayout/state_in.json", "sha256": "8bbbb272fcbae1f9f875f02f7fae97bb73751ce58d1f651e21b7928aaf9cee9d", "bytes": 21}, {"path": "flow/01-klayout-readlayout/state_out.json", "sha256": "7145aabdd5d0d77e24140a1d881fbdfd8b65438087ba3a2e3ca865a3f9663d27", "bytes": 169}, {"path": "flow/02-klayout-checktoplevel/config.json", "sha256": "90cba1c38244603f9829cff5ab1cd07fb2c2494718c1cae57d6c7d5d153a5132", "bytes": 12012}, {"path": "flow/02-klayout-checktoplevel/klayout-checktoplevel.log", "sha256": "4e31438aabf918c7578c3e94f54c632c6383e0c1288803c0c62a7365a5c9cfc3", "bytes": 184}, {"path": "flow/02-klayout-checktoplevel/klayout-checktoplevel.process_stats.json", "sha256": "bbc3d985a2875b727f324f87a2cc00de0c6ec301d131e52d34c5bf506c5a1350", "bytes": 375}, {"path": "flow/02-klayout-checktoplevel/runtime.txt", "sha256": "6cc190c9d59e239f70416f5c62434bdb0faa640c8c30c06de2da21cc37b7ce31", "bytes": 12}, {"path": "flow/02-klayout-checktoplevel/state_in.json", "sha256": "7145aabdd5d0d77e24140a1d881fbdfd8b65438087ba3a2e3ca865a3f9663d27", "bytes": 169}, {"path": "flow/02-klayout-checktoplevel/state_out.json", "sha256": "7145aabdd5d0d77e24140a1d881fbdfd8b65438087ba3a2e3ca865a3f9663d27", "bytes": 169}, {"path": "flow/03-klayout-checksize/config.json", "sha256": "04a98723aca1ad3dcc5e1ff6b88f23a479ff68f4d18d625e1d67e465911e221e", "bytes": 11617}, {"path": "flow/03-klayout-checksize/klayout-checksize.log", "sha256": "044bfe1854e73877262598d84a95b90f126f0377f375e28c96c221ce497e7154", "bytes": 170}, {"path": "flow/03-klayout-checksize/klayout-checksize.process_stats.json", "sha256": "adde23e4c8bb78b47b0669b75ed1680d090ebb9ade0b39f992b7866b5c496b72", "bytes": 364}, {"path": "flow/03-klayout-checksize/runtime.txt", "sha256": "29aea98b53a2a0201ae440cb2cd233b0714fd7aa6f248ebccc2c35d9ba830aa7", "bytes": 12}, {"path": "flow/03-klayout-checksize/state_in.json", "sha256": "7145aabdd5d0d77e24140a1d881fbdfd8b65438087ba3a2e3ca865a3f9663d27", "bytes": 169}, {"path": "flow/03-klayout-checksize/state_out.json", "sha256": "7145aabdd5d0d77e24140a1d881fbdfd8b65438087ba3a2e3ca865a3f9663d27", "bytes": 169}, {"path": "flow/04-klayout-checkpadmask/config.json", "sha256": "7131923895dce89fb89307528ab2cd61c5804e35669bc6f6afd48a824fea7a2d", "bytes": 11620}, {"path": "flow/04-klayout-checkpadmask/klayout-checkpadmask.log", "sha256": "ef2dea1290a4eb4acb959f770099de17f6c0f99c4fd67c4f3afb80937945edad", "bytes": 27}, {"path": "flow/04-klayout-checkpadmask/klayout-checkpadmask.process_stats.json", "sha256": "c348f29fdcab97e47ccea8df80334431099b10aba61a729e19d0b7416be9e922", "bytes": 374}, {"path": "flow/04-klayout-checkpadmask/runtime.txt", "sha256": "e0c5c8f28bc8748cf83fd4eb759151b60a1c3c9b41f389c11dcf156c520611e6", "bytes": 12}, {"path": "flow/04-klayout-checkpadmask/state_in.json", "sha256": "7145aabdd5d0d77e24140a1d881fbdfd8b65438087ba3a2e3ca865a3f9663d27", "bytes": 169}, {"path": "flow/04-klayout-checkpadmask/state_out.json", "sha256": "7145aabdd5d0d77e24140a1d881fbdfd8b65438087ba3a2e3ca865a3f9663d27", "bytes": 169}, {"path": "flow/05-klayout-generateid/config.json", "sha256": "2f47ac9f51bf7490e7da725fef213ddb450cfda264f10f199f0661181e1a5865", "bytes": 11618}, {"path": "flow/05-klayout-generateid/klayout-generateid.log", "sha256": "79fd3dc1f0c441ee253d170b1ec798196baf6ac31c67d0f95b98ab80a6da2824", "bytes": 1835}, {"path": "flow/05-klayout-generateid/klayout-generateid.process_stats.json", "sha256": "0edde935a47a64f783e29f75e58d65ada2b71b87661e6a21254ea07834b5c206", "bytes": 376}, {"path": "flow/05-klayout-generateid/runtime.txt", "sha256": "1cb8972ee2d5dbc1e57d15bf13d2117311ee0469c8a866d2aa81a467ff7c9fde", "bytes": 12}, {"path": "flow/05-klayout-generateid/state_in.json", "sha256": "7145aabdd5d0d77e24140a1d881fbdfd8b65438087ba3a2e3ca865a3f9663d27", "bytes": 169}, {"path": "flow/05-klayout-generateid/state_out.json", "sha256": "09a16a3a974eb01876f91a40ed9598cc15f208af0c07024b947af3bf50ad2277", "bytes": 169}, {"path": "flow/06-klayout-render/config.json", "sha256": "7351cc363f1b4be08b3d09aa091c36ea08494ffae34489ce04248f11a4374fb7", "bytes": 12253}, {"path": "flow/06-klayout-render/klayout-render.log", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow/06-klayout-render/klayout-render.process_stats.json", "sha256": "1b88e81411924c616a4a776da3adebec1f80f00500ead7e67f5d45315f3ac764", "bytes": 368}, {"path": "flow/06-klayout-render/runtime.txt", "sha256": "aff067a643a7a82c32eb6d7af6141103a36881f0b41a76d55fc207cbb1515748", "bytes": 12}, {"path": "flow/06-klayout-render/state_in.json", "sha256": "09a16a3a974eb01876f91a40ed9598cc15f208af0c07024b947af3bf50ad2277", "bytes": 169}, {"path": "flow/06-klayout-render/state_out.json", "sha256": "a91053401a4e1f5420a3a0bc227e548f197a29c4089ea60e1dafdf34888141cd", "bytes": 316}, {"path": "flow/07-klayout-density/config.json", "sha256": "18d4518d553af26edaadfa3d45a266a353908ed48ded3084add896b0b7801d5b", "bytes": 12337}, {"path": "flow/07-klayout-density/klayout-density.log", "sha256": "03f6a447f8d73897652d2a1a7398ffca2a3dfb1676ea1cf163c118854aa147e8", "bytes": 11415}, {"path": "flow/07-klayout-density/klayout-density.process_stats.json", "sha256": "800de6c5bf35a22c7db13b1cb0d89facac7a616ac4390f20a926b41f2fd5da7a", "bytes": 375}, {"path": "flow/07-klayout-density/reports/density.klayout.json", "sha256": "985cc131e7b4867a77403682d07e0a7345570015cfe8f148b96a80c5d63912f4", "bytes": 35}, {"path": "flow/07-klayout-density/runtime.txt", "sha256": "8564264565ca9bb3496a9f6baa7941d739633cd57d29bba6d8e1d2c8fcf79391", "bytes": 12}, {"path": "flow/07-klayout-density/state_in.json", "sha256": "a91053401a4e1f5420a3a0bc227e548f197a29c4089ea60e1dafdf34888141cd", "bytes": 316}, {"path": "flow/07-klayout-density/state_out.json", "sha256": "cd61d236f80baaf866f57e0dbbff184df2ccd9334b73d0884243a541596215d0", "bytes": 364}, {"path": "flow/07-klayout-density/xml_drc_report_to_json.log", "sha256": "3bcf612aebee78620e3adf6ce86d9bf59ea1b2cad857b6b43c50fe1262d405d0", "bytes": 45}, {"path": "flow/07-klayout-density/xml_drc_report_to_json.process_stats.json", "sha256": "dc86a4d96e045e29bb1b279373bc7e6cda8edb0ad5ebeb6d3748a7e86b7e8a35", "bytes": 345}, {"path": "flow/08-checker-klayoutdensity/config.json", "sha256": "ccad4a4ccbad6573b8fb19e16a8c7f03f31f92367d047a34a16fa34ff5d6749b", "bytes": 11593}, {"path": "flow/08-checker-klayoutdensity/runtime.txt", "sha256": "4e6d5685d00eae6d3785c34fef0d9816369fad1dd4bb97cf9b87eee9eb08aa4b", "bytes": 12}, {"path": "flow/08-checker-klayoutdensity/state_in.json", "sha256": "cd61d236f80baaf866f57e0dbbff184df2ccd9334b73d0884243a541596215d0", "bytes": 364}, {"path": "flow/08-checker-klayoutdensity/state_out.json", "sha256": "cd61d236f80baaf866f57e0dbbff184df2ccd9334b73d0884243a541596215d0", "bytes": 364}, {"path": "flow/09-klayout-zeroareapolygons/config.json", "sha256": "a08cff5d764921f8ce5739d11597d5248768f9de4183ea2e1e3a7603e8837cee", "bytes": 12015}, {"path": "flow/09-klayout-zeroareapolygons/klayout-zeroareapolygons.log", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow/09-klayout-zeroareapolygons/klayout-zeroareapolygons.process_stats.json", "sha256": "4f343e8ad135a23b9f67eb9ce4985fe646972bb194e5a31d3aec8050eae062f3", "bytes": 371}, {"path": "flow/09-klayout-zeroareapolygons/reports/density.klayout.json", "sha256": "69a4517ecb7f8437795635da6110895bf48a6135ed3506f1f3e3f14334764ce1", "bytes": 1607}, {"path": "flow/09-klayout-zeroareapolygons/runtime.txt", "sha256": "92a7af1a838cb7ca43b266b3ef8072c1429871ece099b4f79341911421088b01", "bytes": 12}, {"path": "flow/09-klayout-zeroareapolygons/state_in.json", "sha256": "cd61d236f80baaf866f57e0dbbff184df2ccd9334b73d0884243a541596215d0", "bytes": 364}, {"path": "flow/09-klayout-zeroareapolygons/state_out.json", "sha256": "22b671cf4cc4f369cd840a1784e74f9110f067bfaaac53bb70154752eae71e11", "bytes": 413}, {"path": "flow/09-klayout-zeroareapolygons/xml_drc_report_to_json.log", "sha256": "c053120105c6f8695d73d28e61f4c1686f5f4e77d76539794f37c740e982f319", "bytes": 50}, {"path": "flow/09-klayout-zeroareapolygons/xml_drc_report_to_json.process_stats.json", "sha256": "3a5c66c3c3d42243587c389c75fd30aab8c7fe8ec5469ae739e0af710f16c753", "bytes": 345}, {"path": "flow/10-checker-klayoutzeroareapolygons/config.json", "sha256": "4ec2bf579b76ab093771ad09c170c8f2fcc5c4cdf13bd5e25fce310479aca0fa", "bytes": 11613}, {"path": "flow/10-checker-klayoutzeroareapolygons/runtime.txt", "sha256": "4e6d5685d00eae6d3785c34fef0d9816369fad1dd4bb97cf9b87eee9eb08aa4b", "bytes": 12}, {"path": "flow/10-checker-klayoutzeroareapolygons/state_in.json", "sha256": "22b671cf4cc4f369cd840a1784e74f9110f067bfaaac53bb70154752eae71e11", "bytes": 413}, {"path": "flow/10-checker-klayoutzeroareapolygons/state_out.json", "sha256": "22b671cf4cc4f369cd840a1784e74f9110f067bfaaac53bb70154752eae71e11", "bytes": 413}, {"path": "flow/11-klayout-antenna/config.json", "sha256": "d4ec28bbe57e5e857df55a9aa81ac533236a7c13bb4cb07200256d80af490728", "bytes": 12300}, {"path": "flow/11-klayout-antenna/klayout-antenna.log", "sha256": "32e2c10104742023038302dd4455a7906f2c45ad21b7712d849ae88fe5c13222", "bytes": 14213}, {"path": "flow/11-klayout-antenna/klayout-antenna.process_stats.json", "sha256": "85277dda2f2a2156950c6061b32ff53855581f79cd073f72e8575b52167e9835", "bytes": 373}, {"path": "flow/11-klayout-antenna/reports/antenna.klayout.json", "sha256": "8d6289c9c1cc6c77dc9d3dac6ee7fd3d7d8c92d9f295984393db475ceecea0d4", "bytes": 659}, {"path": "flow/11-klayout-antenna/runtime.txt", "sha256": "3e6d1c44cfd15daf27b15a25a4ca11208a3e1f02a6247ee465115e55bd8531c5", "bytes": 12}, {"path": "flow/11-klayout-antenna/state_in.json", "sha256": "22b671cf4cc4f369cd840a1784e74f9110f067bfaaac53bb70154752eae71e11", "bytes": 413}, {"path": "flow/11-klayout-antenna/state_out.json", "sha256": "c95e4a4e2651f5a5b0400d60a6bbdaac0ccfecb212d2bf9d378d73a730dc825b", "bytes": 457}, {"path": "flow/11-klayout-antenna/xml_drc_report_to_json.log", "sha256": "26254726d4a247299fe7d8676612dc18541e96e27fed4de27f9c8eee8bc059cb", "bytes": 45}, {"path": "flow/11-klayout-antenna/xml_drc_report_to_json.process_stats.json", "sha256": "85d5e89c154c9e738a46c59fd09d0092274aace1736d7b9399aeebda62d133d4", "bytes": 345}, {"path": "flow/12-checker-klayoutantenna/config.json", "sha256": "2896d8321eb61af8a176b5e92a38072ca4499a767edf9825168c92b76f0bb19a", "bytes": 11593}, {"path": "flow/12-checker-klayoutantenna/runtime.txt", "sha256": "5dd108c20c1a7a6c4e3e775791ef6c39feb3e7d3e3b0bfea1d0d3b0ee8ff3cbe", "bytes": 12}, {"path": "flow/12-checker-klayoutantenna/state_in.json", "sha256": "c95e4a4e2651f5a5b0400d60a6bbdaac0ccfecb212d2bf9d378d73a730dc825b", "bytes": 457}, {"path": "flow/12-checker-klayoutantenna/state_out.json", "sha256": "c95e4a4e2651f5a5b0400d60a6bbdaac0ccfecb212d2bf9d378d73a730dc825b", "bytes": 457}, {"path": "flow/13-magic-drc/config.json", "sha256": "fc5473f4820a155a6806907a76bdd686613bd5e65054fd76340f40bc15ebbc7d", "bytes": 54857}, {"path": "flow/13-magic-drc/magic-drc.log", "sha256": "20f24c5ea4ff13df97dbc303453f0951033f8582f627f3b213466c6547e4fa6b", "bytes": 193540}, {"path": "flow/13-magic-drc/magic-drc.process_stats.json", "sha256": "5ba05c2249ad744114af62b510fd190a8011a455bb84dfbf7ee4f31ae468dd98", "bytes": 367}, {"path": "flow/13-magic-drc/reports/drc.magic.rpt", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow/13-magic-drc/runtime.txt", "sha256": "212fa14fd1e29188c307c7eb00fa639421ec513ef36cf7808a114f3a59f9ceac", "bytes": 12}, {"path": "flow/13-magic-drc/state_in.json", "sha256": "c95e4a4e2651f5a5b0400d60a6bbdaac0ccfecb212d2bf9d378d73a730dc825b", "bytes": 457}, {"path": "flow/13-magic-drc/state_out.json", "sha256": "856cf3fc493b750ad9249bd23197dd06175d5f9e8934bdb21cbf0f7dd7aef5a7", "bytes": 495}, {"path": "flow/14-checker-magicdrc/config.json", "sha256": "300ebee301c247e5ecf0054c548b61ab9768f5723557aba83aa4ff96c4da37b8", "bytes": 11582}, {"path": "flow/14-checker-magicdrc/runtime.txt", "sha256": "9ad84bebefa7b9431be40a34856fcc6acfa1c62102890023e029fdf6451e6859", "bytes": 12}, {"path": "flow/14-checker-magicdrc/state_in.json", "sha256": "856cf3fc493b750ad9249bd23197dd06175d5f9e8934bdb21cbf0f7dd7aef5a7", "bytes": 495}, {"path": "flow/14-checker-magicdrc/state_out.json", "sha256": "856cf3fc493b750ad9249bd23197dd06175d5f9e8934bdb21cbf0f7dd7aef5a7", "bytes": 495}, {"path": "flow/15-klayout-drc/config.json", "sha256": "434381c37ed8b11e9b369ac879d2b13a2430d6a87fc59d186ab2fa1f05774e53", "bytes": 12337}, {"path": "flow/15-klayout-drc/klayout-drc.log", "sha256": "f95e0d61c4460f494a956c6351d6efa70560acc04b8ddd03f960225aa3749ac9", "bytes": 97349}, {"path": "flow/15-klayout-drc/klayout-drc.process_stats.json", "sha256": "3065f05ed8536480da0d01232ba56219e1c7c0934d0e700b4a3b84399a7eabf7", "bytes": 369}, {"path": "flow/15-klayout-drc/reports/drc.klayout.json", "sha256": "9a025c887ecc1fe027cd87a919df5d8e6ee0c9241fcfe6e23a0bb8fe139ff333", "bytes": 14310}, {"path": "flow/15-klayout-drc/runtime.txt", "sha256": "cb0cf16c20eb8d1160fcd7a9b1f611ad1c067b2d257b34a1e20e4363508e870e", "bytes": 12}, {"path": "flow/15-klayout-drc/state_in.json", "sha256": "856cf3fc493b750ad9249bd23197dd06175d5f9e8934bdb21cbf0f7dd7aef5a7", "bytes": 495}, {"path": "flow/15-klayout-drc/state_out.json", "sha256": "61e53c4616daae356be29c3c03f26170c3853fce68c499779d5ba03deb875dc1", "bytes": 535}, {"path": "flow/15-klayout-drc/xml_drc_report_to_json.log", "sha256": "d145c58244c876c4aca168707ecf2096ffe222eb25210e8ed44702961da6082a", "bytes": 41}, {"path": "flow/15-klayout-drc/xml_drc_report_to_json.process_stats.json", "sha256": "43fb8e8396a22a8e7dc3f18ee507596b09d0cfbc537dcd3c737ce79cc358380e", "bytes": 345}, {"path": "flow/16-checker-klayoutdrc/config.json", "sha256": "cf5354d688fb309dc1e4423f1d6b4acffaad1b4d974d295ed071d440e30b1352", "bytes": 11585}, {"path": "flow/16-checker-klayoutdrc/runtime.txt", "sha256": "4e6d5685d00eae6d3785c34fef0d9816369fad1dd4bb97cf9b87eee9eb08aa4b", "bytes": 12}, {"path": "flow/16-checker-klayoutdrc/state_in.json", "sha256": "61e53c4616daae356be29c3c03f26170c3853fce68c499779d5ba03deb875dc1", "bytes": 535}, {"path": "flow/16-checker-klayoutdrc/state_out.json", "sha256": "61e53c4616daae356be29c3c03f26170c3853fce68c499779d5ba03deb875dc1", "bytes": 535}, {"path": "flow/17-klayout-writelayout/config.json", "sha256": "25569fb8ca6a8b23a0d0dd41d01f6d649b761eb722f1a97b978cee8caa5a0aae", "bytes": 11586}, {"path": "flow/17-klayout-writelayout/runtime.txt", "sha256": "5dd108c20c1a7a6c4e3e775791ef6c39feb3e7d3e3b0bfea1d0d3b0ee8ff3cbe", "bytes": 12}, {"path": "flow/17-klayout-writelayout/state_in.json", "sha256": "61e53c4616daae356be29c3c03f26170c3853fce68c499779d5ba03deb875dc1", "bytes": 535}, {"path": "flow/17-klayout-writelayout/state_out.json", "sha256": "61e53c4616daae356be29c3c03f26170c3853fce68c499779d5ba03deb875dc1", "bytes": 535}, {"path": "flow/error.log", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow/final/metrics.json", "sha256": "6c3a79b2fcd586e74d2ec512994da1d45bf4b676331a2c46a96dbd2ad8c3fbab", "bytes": 197}, {"path": "flow/flow.log", "sha256": "dc57efba21f709c60b73533a89cae47df9d35b36a5c68fdd36bb1b409bfe84d0", "bytes": 4919}, {"path": "flow/resolved.json", "sha256": "0d5e11a1e33c0c0d5b67f822fbeed31f36893229314158500757ba1278a3b57a", "bytes": 56997}, {"path": "flow/warning.log", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow-files.txt", "sha256": "d07fb4d7dbf50ed5d2d737fe32ab3cbc649ab7ed46132f9268c7f20cf11bf187", "bytes": 5862}, {"path": "harness.log", "sha256": "65673c26a944538fb3168d854580e5a8a8442117b5f6e8d78449c80c5ac0770d", "bytes": 2457}, {"path": "phases.txt", "sha256": "4729dfa045d6ffd301b9e0f1ec153df46d887b99994d42954987767a78d5cec1", "bytes": 410}, {"path": "precheck.json", "sha256": "84c66efa3fa547a1bd008d0e9289d2b56023626935bf84684f553e0072681876", "bytes": 4302}, {"path": "run.json", "sha256": "34278faff2723fa63a8aeb7c8af01c113e487f48bd89bec0ae82604d81dccab7", "bytes": 620}, {"path": "status.json", "sha256": "3f3f29f4c48b9eb37a3e550ebee8bac2041ce2cb4c3205178d7263737748cad3", "bytes": 540}, {"path": "tools.json", "sha256": "c8862097bbfdec6f7dee747c72a0a03a5e4032ea48ee441fb4bb10db258bed59", "bytes": 703}]

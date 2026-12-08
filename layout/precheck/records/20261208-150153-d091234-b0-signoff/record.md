# 20261208-150153-d091234-b0-signoff

**Status**: pass

## Created (UTC)

- "2026-12-08T15:01:53+00:00"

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

- "5b40e9e48bbbf1e2d9b1f2ac5adaaab6606085ef31ec0aaf06c44016cf8ee598"

## Job

- **group**: ws3-precheck-b0-signoff
- **shard**: s00
- **state**: done
- **ok**: true
- **exit_code**: 0
- **failure_reason**: null
- **wall_seconds**: 4160
- **instance_type**: m6i.4xlarge
- **image_id**: EC2_IMAGE_1
- **retry_count**: 0
- **started_at**: 2026-12-08T13:42:47Z
- **outputs**:
  - **found**: ["precheck/out"]
  - **missing**: []

## Input

- **bytes**: 169918378
- **name**: b0-signoff.gds
- **sha256**: 6ae584694678d40cfcf37d97036f7ce58078734ca6905bfd7785dabae14bf4ee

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
- **fetch the PDK (open_pdks 90e033ba34bd5ee3091c8ea0d61c04c5f038fd74)**: 72
- **install nix 2.28.4**: 14
- **precheck b0-signoff.gds id=FFFFFFFF threads=4 workers=4 cob=1**: 4071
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

- "RUN_2026-12-08_13-44-17"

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

- [{"path": "console.log", "sha256": "27f912d3a521379487ea97b5595e150cbb91bb8669831576e51ce9dfd9d23829", "bytes": 540703}, {"path": "flow/01-klayout-readlayout/config.json", "sha256": "59aa2ab2319c2c5deaca56ddb3d3223fc95f7809c6edb63ac5cd1ec5e2dccc88", "bytes": 11363}, {"path": "flow/01-klayout-readlayout/klayout-readlayout.log", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow/01-klayout-readlayout/klayout-readlayout.process_stats.json", "sha256": "ed31b62452efaee2183525fe6b04f8a54543848e29fbe45374987c9385e7fc6b", "bytes": 376}, {"path": "flow/01-klayout-readlayout/runtime.txt", "sha256": "5449792f910b8b8c210c1a4f14e13f9b20687fc6fd03e826868d0b38b619ca49", "bytes": 12}, {"path": "flow/01-klayout-readlayout/state_in.json", "sha256": "8bbbb272fcbae1f9f875f02f7fae97bb73751ce58d1f651e21b7928aaf9cee9d", "bytes": 21}, {"path": "flow/01-klayout-readlayout/state_out.json", "sha256": "3180ffd8a17017106c1e9383ca9bfe315c18dec773284dd3116fd41b7bf8b316", "bytes": 162}, {"path": "flow/02-klayout-checktoplevel/config.json", "sha256": "961bd6a399b0fe011b7a90e85a3edc0da7310f05cf342d65fc3212fb9f6bffd2", "bytes": 11690}, {"path": "flow/02-klayout-checktoplevel/klayout-checktoplevel.log", "sha256": "34251b9d434c1488673b776f4157be11d6c77e4272a0157434854f4a4fd2eebc", "bytes": 177}, {"path": "flow/02-klayout-checktoplevel/klayout-checktoplevel.process_stats.json", "sha256": "e2e53cb3dec894909ac798d51d3b293ecc6331e0c6e573596d2dc73bb4b0c0d5", "bytes": 362}, {"path": "flow/02-klayout-checktoplevel/runtime.txt", "sha256": "bbba344b62169ccc58358c5fba2c629900683b0f2e0efeaf3a851e0f4b2b9888", "bytes": 12}, {"path": "flow/02-klayout-checktoplevel/state_in.json", "sha256": "3180ffd8a17017106c1e9383ca9bfe315c18dec773284dd3116fd41b7bf8b316", "bytes": 162}, {"path": "flow/02-klayout-checktoplevel/state_out.json", "sha256": "3180ffd8a17017106c1e9383ca9bfe315c18dec773284dd3116fd41b7bf8b316", "bytes": 162}, {"path": "flow/03-klayout-checksize/config.json", "sha256": "6636423a566226d69d6fbc79322a3d1529acf3db750044e663cb62c00b90909b", "bytes": 11316}, {"path": "flow/03-klayout-checksize/klayout-checksize.log", "sha256": "044bfe1854e73877262598d84a95b90f126f0377f375e28c96c221ce497e7154", "bytes": 170}, {"path": "flow/03-klayout-checksize/klayout-checksize.process_stats.json", "sha256": "a9ed560b8fc8ffbd174a50f81f16909148e6bb071dd47e44cf112f249e8e4ccb", "bytes": 376}, {"path": "flow/03-klayout-checksize/runtime.txt", "sha256": "6934539f1b9c0dd6c661c4e4c642d2d6ab98b3245dea4aceb9f8e7dcb9009416", "bytes": 12}, {"path": "flow/03-klayout-checksize/state_in.json", "sha256": "3180ffd8a17017106c1e9383ca9bfe315c18dec773284dd3116fd41b7bf8b316", "bytes": 162}, {"path": "flow/03-klayout-checksize/state_out.json", "sha256": "3180ffd8a17017106c1e9383ca9bfe315c18dec773284dd3116fd41b7bf8b316", "bytes": 162}, {"path": "flow/04-klayout-checkpadmask/config.json", "sha256": "9fe4a80da78ada5a3842bf6fbdd56a15dc9fc21a8e325e89292ef14b23243570", "bytes": 11319}, {"path": "flow/04-klayout-checkpadmask/klayout-checkpadmask.log", "sha256": "ef2dea1290a4eb4acb959f770099de17f6c0f99c4fd67c4f3afb80937945edad", "bytes": 27}, {"path": "flow/04-klayout-checkpadmask/klayout-checkpadmask.process_stats.json", "sha256": "4b03b9357f1a5f5a9e515102269612676262e337ad2ab124141ed7993fabfaa4", "bytes": 374}, {"path": "flow/04-klayout-checkpadmask/runtime.txt", "sha256": "8f0f15ded390c90174af94d4636b8efc77aa7c8cae553bd1477481d63d57df85", "bytes": 12}, {"path": "flow/04-klayout-checkpadmask/state_in.json", "sha256": "3180ffd8a17017106c1e9383ca9bfe315c18dec773284dd3116fd41b7bf8b316", "bytes": 162}, {"path": "flow/04-klayout-checkpadmask/state_out.json", "sha256": "3180ffd8a17017106c1e9383ca9bfe315c18dec773284dd3116fd41b7bf8b316", "bytes": 162}, {"path": "flow/05-klayout-generateid/config.json", "sha256": "37f4f812306cf442464632efaceb8438e6158d7096962914904651b54915ae4e", "bytes": 11317}, {"path": "flow/05-klayout-generateid/klayout-generateid.log", "sha256": "79fd3dc1f0c441ee253d170b1ec798196baf6ac31c67d0f95b98ab80a6da2824", "bytes": 1835}, {"path": "flow/05-klayout-generateid/klayout-generateid.process_stats.json", "sha256": "e9176f1e7dd0691afacb53fdedd76ebb06fd55a25fb6d07e8702ba0e31b0e925", "bytes": 375}, {"path": "flow/05-klayout-generateid/runtime.txt", "sha256": "c67b9e26fda3b09d506c909ae30fda31b972351e2fa554141fd34fa006f45298", "bytes": 12}, {"path": "flow/05-klayout-generateid/state_in.json", "sha256": "3180ffd8a17017106c1e9383ca9bfe315c18dec773284dd3116fd41b7bf8b316", "bytes": 162}, {"path": "flow/05-klayout-generateid/state_out.json", "sha256": "e6c4a12e03255129cadbb4570b699e83bd02cad41effe1e884574a375a46e7ba", "bytes": 162}, {"path": "flow/06-klayout-render/config.json", "sha256": "720ba5f5d21f174f75824f904041fbc672cf7fa90c65c7238845a36e9d343c03", "bytes": 11931}, {"path": "flow/06-klayout-render/klayout-render.log", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow/06-klayout-render/klayout-render.process_stats.json", "sha256": "d2ae19054656a3b6e040805c5151b1879913ba575b4d7ec792b0c4bd31b23796", "bytes": 367}, {"path": "flow/06-klayout-render/runtime.txt", "sha256": "d8c2edacbc474e82fa39cb7616b74dca66020d8dd654f5891fc674294360949a", "bytes": 12}, {"path": "flow/06-klayout-render/state_in.json", "sha256": "e6c4a12e03255129cadbb4570b699e83bd02cad41effe1e884574a375a46e7ba", "bytes": 162}, {"path": "flow/06-klayout-render/state_out.json", "sha256": "97be081d973a1a84f7a048beaf983c2cd98e44c1e708a5cdb02d9abbb960565b", "bytes": 302}, {"path": "flow/07-klayout-density/config.json", "sha256": "a4badbabf96a51f00a0cf6b0185f656eb24cf99c3bfc71083557331f224afdca", "bytes": 12008}, {"path": "flow/07-klayout-density/klayout-density.log", "sha256": "7d49ecd75faa9d6aca15d5b5024a20d706344f3b0e54e32660c08aa5fbd0b657", "bytes": 11378}, {"path": "flow/07-klayout-density/klayout-density.process_stats.json", "sha256": "2e832a50fa9cf02f5bc35878c46d6b1afddfc1cdac6c4da02f5e3f74914b6cc4", "bytes": 375}, {"path": "flow/07-klayout-density/reports/density.klayout.json", "sha256": "985cc131e7b4867a77403682d07e0a7345570015cfe8f148b96a80c5d63912f4", "bytes": 35}, {"path": "flow/07-klayout-density/runtime.txt", "sha256": "2a7fb71d8a76f3752e9ab4cd6d4c6ad363c9bad10a9255b1b1e63cb9e9534596", "bytes": 12}, {"path": "flow/07-klayout-density/state_in.json", "sha256": "97be081d973a1a84f7a048beaf983c2cd98e44c1e708a5cdb02d9abbb960565b", "bytes": 302}, {"path": "flow/07-klayout-density/state_out.json", "sha256": "fea8d83cac1ea68bb318d23b75cc2ec609f616fabb4825c9ac614a31f190f2b9", "bytes": 350}, {"path": "flow/07-klayout-density/xml_drc_report_to_json.log", "sha256": "3bcf612aebee78620e3adf6ce86d9bf59ea1b2cad857b6b43c50fe1262d405d0", "bytes": 45}, {"path": "flow/07-klayout-density/xml_drc_report_to_json.process_stats.json", "sha256": "7043cd3b6a27d9d4e7436f50f8eb385b945e5fab9f9b08ba459c68cad9342eee", "bytes": 345}, {"path": "flow/08-checker-klayoutdensity/config.json", "sha256": "f6b92a8d3c608a6b4c4e9ffb7b5223895225f66c6e0dca6a5ba092c98ab2e62f", "bytes": 11292}, {"path": "flow/08-checker-klayoutdensity/runtime.txt", "sha256": "4e6d5685d00eae6d3785c34fef0d9816369fad1dd4bb97cf9b87eee9eb08aa4b", "bytes": 12}, {"path": "flow/08-checker-klayoutdensity/state_in.json", "sha256": "fea8d83cac1ea68bb318d23b75cc2ec609f616fabb4825c9ac614a31f190f2b9", "bytes": 350}, {"path": "flow/08-checker-klayoutdensity/state_out.json", "sha256": "fea8d83cac1ea68bb318d23b75cc2ec609f616fabb4825c9ac614a31f190f2b9", "bytes": 350}, {"path": "flow/09-klayout-zeroareapolygons/config.json", "sha256": "5918ab44a1dd7b004b4f064f73cef5e5956f634e49238e4a2650e499e22f73f1", "bytes": 11693}, {"path": "flow/09-klayout-zeroareapolygons/klayout-zeroareapolygons.log", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow/09-klayout-zeroareapolygons/klayout-zeroareapolygons.process_stats.json", "sha256": "2d98303c17ff5d7c623b9cb007680867e24b9f32173e133518631be66b9fd02e", "bytes": 372}, {"path": "flow/09-klayout-zeroareapolygons/reports/density.klayout.json", "sha256": "9c71ebb3d8550c70a6c54d7d0015f4ad5057c92a60415e00c19f0210a4e22cbf", "bytes": 1607}, {"path": "flow/09-klayout-zeroareapolygons/runtime.txt", "sha256": "4b72a900588b1261dce745eee5d26e55b8d34bec8b2ba4ccc25a248ed86f7700", "bytes": 12}, {"path": "flow/09-klayout-zeroareapolygons/state_in.json", "sha256": "fea8d83cac1ea68bb318d23b75cc2ec609f616fabb4825c9ac614a31f190f2b9", "bytes": 350}, {"path": "flow/09-klayout-zeroareapolygons/state_out.json", "sha256": "8c5c1e9f90f34585225ed615e1be0e9be2772da7545867a65d6dca4fe9b94745", "bytes": 399}, {"path": "flow/09-klayout-zeroareapolygons/xml_drc_report_to_json.log", "sha256": "c053120105c6f8695d73d28e61f4c1686f5f4e77d76539794f37c740e982f319", "bytes": 50}, {"path": "flow/09-klayout-zeroareapolygons/xml_drc_report_to_json.process_stats.json", "sha256": "68fb41aced89305bb1f640f51a1c081e845e20a3239a11fa0a4081e24421d398", "bytes": 345}, {"path": "flow/10-checker-klayoutzeroareapolygons/config.json", "sha256": "64e451b3531e08b3ed8924defa0de24eef005bc7c79da476debce40f5c0b5f63", "bytes": 11312}, {"path": "flow/10-checker-klayoutzeroareapolygons/runtime.txt", "sha256": "4e6d5685d00eae6d3785c34fef0d9816369fad1dd4bb97cf9b87eee9eb08aa4b", "bytes": 12}, {"path": "flow/10-checker-klayoutzeroareapolygons/state_in.json", "sha256": "8c5c1e9f90f34585225ed615e1be0e9be2772da7545867a65d6dca4fe9b94745", "bytes": 399}, {"path": "flow/10-checker-klayoutzeroareapolygons/state_out.json", "sha256": "8c5c1e9f90f34585225ed615e1be0e9be2772da7545867a65d6dca4fe9b94745", "bytes": 399}, {"path": "flow/11-klayout-antenna/config.json", "sha256": "8c779f803a1dc8f5854184ef02f97bb01efd68a5a50fb93faccce567a91796b2", "bytes": 11971}, {"path": "flow/11-klayout-antenna/klayout-antenna.log", "sha256": "1177130fff05125408970bee7bd08cfb58f2c86a32bd43191dc39540c996d96c", "bytes": 14183}, {"path": "flow/11-klayout-antenna/klayout-antenna.process_stats.json", "sha256": "8e08f3a7b7e972a4eb3bc10705958fe094b2954d12dfce505c9f3d30444a2450", "bytes": 374}, {"path": "flow/11-klayout-antenna/reports/antenna.klayout.json", "sha256": "8d6289c9c1cc6c77dc9d3dac6ee7fd3d7d8c92d9f295984393db475ceecea0d4", "bytes": 659}, {"path": "flow/11-klayout-antenna/runtime.txt", "sha256": "62cb25ac2229498814fd2d1ac08ad3b5aee621906e0618c35d6a945a1f3ec0b0", "bytes": 12}, {"path": "flow/11-klayout-antenna/state_in.json", "sha256": "8c5c1e9f90f34585225ed615e1be0e9be2772da7545867a65d6dca4fe9b94745", "bytes": 399}, {"path": "flow/11-klayout-antenna/state_out.json", "sha256": "2d42d660fe02da70306a147db3f833f2867a56ab5fbbcf1501684ae427057ca8", "bytes": 443}, {"path": "flow/11-klayout-antenna/xml_drc_report_to_json.log", "sha256": "26254726d4a247299fe7d8676612dc18541e96e27fed4de27f9c8eee8bc059cb", "bytes": 45}, {"path": "flow/11-klayout-antenna/xml_drc_report_to_json.process_stats.json", "sha256": "3ec75023e56a1056fee7a974e45df58c610ca4e46a94ac5360bc24765b1e3cc8", "bytes": 346}, {"path": "flow/12-checker-klayoutantenna/config.json", "sha256": "2ae78f4fe2557e7fe3d064be78da8fb4d7175c28286741e7fae88d6b440e6373", "bytes": 11292}, {"path": "flow/12-checker-klayoutantenna/runtime.txt", "sha256": "5dd108c20c1a7a6c4e3e775791ef6c39feb3e7d3e3b0bfea1d0d3b0ee8ff3cbe", "bytes": 12}, {"path": "flow/12-checker-klayoutantenna/state_in.json", "sha256": "2d42d660fe02da70306a147db3f833f2867a56ab5fbbcf1501684ae427057ca8", "bytes": 443}, {"path": "flow/12-checker-klayoutantenna/state_out.json", "sha256": "2d42d660fe02da70306a147db3f833f2867a56ab5fbbcf1501684ae427057ca8", "bytes": 443}, {"path": "flow/13-magic-drc/config.json", "sha256": "b779dfdc6d156c55fec78c0c1935d237a9162d88cf73433d2fb8ef2d8efb02ce", "bytes": 52932}, {"path": "flow/13-magic-drc/magic-drc.log", "sha256": "65d3e4f7fbbfe25c1cca9aeb1bef6868f4af3a73e6b54d7b7ff8ea761c985469", "bytes": 169417}, {"path": "flow/13-magic-drc/magic-drc.process_stats.json", "sha256": "24c25a44a5dff12eef48a90abf5b67475f73be1d29d8939678e32fa9bd21b67d", "bytes": 368}, {"path": "flow/13-magic-drc/reports/drc.magic.rpt", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow/13-magic-drc/runtime.txt", "sha256": "1a15d0a4eed9f6e36cd23906c9292dee08504b7e684364e0b2f3f0c3f8242896", "bytes": 12}, {"path": "flow/13-magic-drc/state_in.json", "sha256": "2d42d660fe02da70306a147db3f833f2867a56ab5fbbcf1501684ae427057ca8", "bytes": 443}, {"path": "flow/13-magic-drc/state_out.json", "sha256": "de7c769d313266a1a8b1948e257e232803306c0fe1a300d4af8800953df4582a", "bytes": 481}, {"path": "flow/14-checker-magicdrc/config.json", "sha256": "c69ff2e3eb8f9a190d3737c55ff154e6867609108986137caff3c57a145b30d6", "bytes": 11281}, {"path": "flow/14-checker-magicdrc/runtime.txt", "sha256": "5dd108c20c1a7a6c4e3e775791ef6c39feb3e7d3e3b0bfea1d0d3b0ee8ff3cbe", "bytes": 12}, {"path": "flow/14-checker-magicdrc/state_in.json", "sha256": "de7c769d313266a1a8b1948e257e232803306c0fe1a300d4af8800953df4582a", "bytes": 481}, {"path": "flow/14-checker-magicdrc/state_out.json", "sha256": "de7c769d313266a1a8b1948e257e232803306c0fe1a300d4af8800953df4582a", "bytes": 481}, {"path": "flow/15-klayout-drc/config.json", "sha256": "b4f5f76d925d0f8dc7d92ec9eed3a3b23f458f9934e97810126625044b6725fa", "bytes": 12008}, {"path": "flow/15-klayout-drc/klayout-drc.log", "sha256": "c7690b4dd1fb9fe3b680012d2d34f2dcdc216e5eaccda8e2d3b73bf426274a3e", "bytes": 97323}, {"path": "flow/15-klayout-drc/klayout-drc.process_stats.json", "sha256": "a8db76603d777ff623b4cc61d7c93b9db141107d4ea592df409126b433cb7539", "bytes": 368}, {"path": "flow/15-klayout-drc/reports/drc.klayout.json", "sha256": "be2e0a747cb688fce44f85deaa322967c70c526ead3758ba54d63b716b38db47", "bytes": 14310}, {"path": "flow/15-klayout-drc/runtime.txt", "sha256": "7cbdf910284bfa211cf2fa5755b70bbe63c4c8cf3c3e4732f21d4201d6d563b7", "bytes": 12}, {"path": "flow/15-klayout-drc/state_in.json", "sha256": "de7c769d313266a1a8b1948e257e232803306c0fe1a300d4af8800953df4582a", "bytes": 481}, {"path": "flow/15-klayout-drc/state_out.json", "sha256": "3c09d16195fb32e0b1c7fe9c3bbda647512adedf3a98073f03675b7fb019a55e", "bytes": 521}, {"path": "flow/15-klayout-drc/xml_drc_report_to_json.log", "sha256": "d145c58244c876c4aca168707ecf2096ffe222eb25210e8ed44702961da6082a", "bytes": 41}, {"path": "flow/15-klayout-drc/xml_drc_report_to_json.process_stats.json", "sha256": "1201a1992fa9d6682d733896b6c5b90b25941fc2f5c091220d38228567011a3b", "bytes": 346}, {"path": "flow/16-checker-klayoutdrc/config.json", "sha256": "f1b656ffdfb5a4409d07ef856ab0d586ab6707aee2898f8c7c13c2ff45b6c267", "bytes": 11284}, {"path": "flow/16-checker-klayoutdrc/runtime.txt", "sha256": "5dd108c20c1a7a6c4e3e775791ef6c39feb3e7d3e3b0bfea1d0d3b0ee8ff3cbe", "bytes": 12}, {"path": "flow/16-checker-klayoutdrc/state_in.json", "sha256": "3c09d16195fb32e0b1c7fe9c3bbda647512adedf3a98073f03675b7fb019a55e", "bytes": 521}, {"path": "flow/16-checker-klayoutdrc/state_out.json", "sha256": "3c09d16195fb32e0b1c7fe9c3bbda647512adedf3a98073f03675b7fb019a55e", "bytes": 521}, {"path": "flow/17-klayout-writelayout/config.json", "sha256": "0cd2bd68d7f8b1a6c5d9ea5af16648c3ab7a025e1352a555db0a4d93369bbceb", "bytes": 11285}, {"path": "flow/17-klayout-writelayout/runtime.txt", "sha256": "5dd108c20c1a7a6c4e3e775791ef6c39feb3e7d3e3b0bfea1d0d3b0ee8ff3cbe", "bytes": 12}, {"path": "flow/17-klayout-writelayout/state_in.json", "sha256": "3c09d16195fb32e0b1c7fe9c3bbda647512adedf3a98073f03675b7fb019a55e", "bytes": 521}, {"path": "flow/17-klayout-writelayout/state_out.json", "sha256": "3c09d16195fb32e0b1c7fe9c3bbda647512adedf3a98073f03675b7fb019a55e", "bytes": 521}, {"path": "flow/error.log", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow/final/metrics.json", "sha256": "6c3a79b2fcd586e74d2ec512994da1d45bf4b676331a2c46a96dbd2ad8c3fbab", "bytes": 197}, {"path": "flow/flow.log", "sha256": "55751898e526b84fd60e69f33ce99bb3ab5519f3c0867370d1c7b87b5f03fc6d", "bytes": 4901}, {"path": "flow/resolved.json", "sha256": "464acc5a4bdd68bad36da40d63305a5b3f86cf830c1d3abc7901023d6d7aae6c", "bytes": 55019}, {"path": "flow/warning.log", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow-files.txt", "sha256": "ff0c031421f95d695cdebaca621c240a7e909c774590ada828078299f0f0007a", "bytes": 5862}, {"path": "harness.log", "sha256": "c3a521e76fb807167c8f6aa9e185827026b7729b63b9afc569080fa217da3061", "bytes": 2446}, {"path": "phases.txt", "sha256": "b9bb9ffe5c4b661aabd15d3184a4222932362f225f08b881ef7ed76691bbb04a", "bytes": 406}, {"path": "precheck.json", "sha256": "93b3d5b59ac4b1990b1e8cd0e4bf53aff044dd13d6acd649935cb80c3c0d8d37", "bytes": 4293}, {"path": "run.json", "sha256": "a40457562d9be69895b60bd86bb598224a4e454a3a05f0b38ed7d9594025316a", "bytes": 620}, {"path": "status.json", "sha256": "3d1aaa2bfc43f16055d46a9a8dd1bf2f8c5bf6a0fb4ecb396009ab662d8c4993", "bytes": 533}, {"path": "tools.json", "sha256": "c8862097bbfdec6f7dee747c72a0a03a5e4032ea48ee441fb4bb10db258bed59", "bytes": 703}]

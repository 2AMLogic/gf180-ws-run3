# 20261209-005150-85e1b93-b0-r5-signoff

**Status**: pass

## Created (UTC)

- "2026-12-09T00:51:50+00:00"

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

- "2163c72e9a0cd7b64b1f263458cb5b63d4af02b067ba11c2da93f60a706662fe"

## Job

- **group**: ws3-precheck-b0-r5c-signoff
- **shard**: s00
- **state**: done
- **ok**: true
- **exit_code**: 0
- **failure_reason**: null
- **wall_seconds**: 4255
- **instance_type**: m6i.4xlarge
- **image_id**: EC2_IMAGE_1
- **retry_count**: 0
- **started_at**: 2026-12-08T23:38:02Z
- **outputs**:
  - **found**: ["precheck/out"]
  - **missing**: []

## Input

- **bytes**: 170182570
- **name**: b0-r5-signoff.gds
- **sha256**: fdc5c2fc2627e0e002d16eebc450ccf52f28a0f3e4d29b77abb213b46204a2aa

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
- **install nix 2.28.4**: 13
- **precheck b0-r5-signoff.gds id=FFFFFFFF threads=4 workers=4 cob=1**: 4167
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

- "RUN_2026-12-08_23-39-31"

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

- [{"path": "console.log", "sha256": "26176aef82e408d7b7bc1c828ef93332b0348cd4cf27d76d2c9f2746a3cbcf8e", "bytes": 540893}, {"path": "flow/01-klayout-readlayout/config.json", "sha256": "4dcf325826643c17e347b6a35a089beb9baf022c957cb0746014cec94b870dfd", "bytes": 11542}, {"path": "flow/01-klayout-readlayout/klayout-readlayout.log", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow/01-klayout-readlayout/klayout-readlayout.process_stats.json", "sha256": "d2ae792949c6f70737ff8bb8989acaf573b7235e3b7785c2dc4f3a1dc7cfb655", "bytes": 376}, {"path": "flow/01-klayout-readlayout/runtime.txt", "sha256": "98f9e5b37b62eab79ad3b0b70ae320a6cfeb9f0ac712feaaa615aee4ac58b359", "bytes": 12}, {"path": "flow/01-klayout-readlayout/state_in.json", "sha256": "8bbbb272fcbae1f9f875f02f7fae97bb73751ce58d1f651e21b7928aaf9cee9d", "bytes": 21}, {"path": "flow/01-klayout-readlayout/state_out.json", "sha256": "2254cd58e3710831d92a333855187a3a77e6b6c9ef45008cd3208e08f0e1eee3", "bytes": 166}, {"path": "flow/02-klayout-checktoplevel/config.json", "sha256": "484a90b06e2165ed452a85d39e480a204896ddc42409668d3a1e447147a734d5", "bytes": 11874}, {"path": "flow/02-klayout-checktoplevel/klayout-checktoplevel.log", "sha256": "5509426ed8c1a5864decf6869edf4cf80ba91acda90a7de235ca3ed85a5a0e5b", "bytes": 181}, {"path": "flow/02-klayout-checktoplevel/klayout-checktoplevel.process_stats.json", "sha256": "50e247f81dc0c6bb9700edf7a662c3a024f88009e2143efeee2d4caab236139c", "bytes": 362}, {"path": "flow/02-klayout-checktoplevel/runtime.txt", "sha256": "bbba344b62169ccc58358c5fba2c629900683b0f2e0efeaf3a851e0f4b2b9888", "bytes": 12}, {"path": "flow/02-klayout-checktoplevel/state_in.json", "sha256": "2254cd58e3710831d92a333855187a3a77e6b6c9ef45008cd3208e08f0e1eee3", "bytes": 166}, {"path": "flow/02-klayout-checktoplevel/state_out.json", "sha256": "2254cd58e3710831d92a333855187a3a77e6b6c9ef45008cd3208e08f0e1eee3", "bytes": 166}, {"path": "flow/03-klayout-checksize/config.json", "sha256": "2b0b548c371ed3607328c84393084dae72903b92d3a095bb4894015c7cc6725e", "bytes": 11488}, {"path": "flow/03-klayout-checksize/klayout-checksize.log", "sha256": "044bfe1854e73877262598d84a95b90f126f0377f375e28c96c221ce497e7154", "bytes": 170}, {"path": "flow/03-klayout-checksize/klayout-checksize.process_stats.json", "sha256": "8157492ecefa7144a67198d4581c333dab05709dd135fd693157f64c0abe65d9", "bytes": 376}, {"path": "flow/03-klayout-checksize/runtime.txt", "sha256": "9868ba5a8cbd32ce872760a160d97cd998ba2274b8de929eaac8d9fa3fa953f2", "bytes": 12}, {"path": "flow/03-klayout-checksize/state_in.json", "sha256": "2254cd58e3710831d92a333855187a3a77e6b6c9ef45008cd3208e08f0e1eee3", "bytes": 166}, {"path": "flow/03-klayout-checksize/state_out.json", "sha256": "2254cd58e3710831d92a333855187a3a77e6b6c9ef45008cd3208e08f0e1eee3", "bytes": 166}, {"path": "flow/04-klayout-checkpadmask/config.json", "sha256": "d2e4ef98f2259044867b57689a48ee8d4aa07adbe4516668488c3af7eb334828", "bytes": 11491}, {"path": "flow/04-klayout-checkpadmask/klayout-checkpadmask.log", "sha256": "ef2dea1290a4eb4acb959f770099de17f6c0f99c4fd67c4f3afb80937945edad", "bytes": 27}, {"path": "flow/04-klayout-checkpadmask/klayout-checkpadmask.process_stats.json", "sha256": "c58477f363185b35c4d53bc39fa487c7001214667f1fb85e95b8149238128e95", "bytes": 374}, {"path": "flow/04-klayout-checkpadmask/runtime.txt", "sha256": "d6f98a97d67af652e72d5cd23e65d287af57cb4d12b1490533fef302cfca7a4b", "bytes": 12}, {"path": "flow/04-klayout-checkpadmask/state_in.json", "sha256": "2254cd58e3710831d92a333855187a3a77e6b6c9ef45008cd3208e08f0e1eee3", "bytes": 166}, {"path": "flow/04-klayout-checkpadmask/state_out.json", "sha256": "2254cd58e3710831d92a333855187a3a77e6b6c9ef45008cd3208e08f0e1eee3", "bytes": 166}, {"path": "flow/05-klayout-generateid/config.json", "sha256": "d1e57b61ce7f232512bf3b5e3587e2dc41850831bc9c28a05ef8bf70bb287083", "bytes": 11489}, {"path": "flow/05-klayout-generateid/klayout-generateid.log", "sha256": "79fd3dc1f0c441ee253d170b1ec798196baf6ac31c67d0f95b98ab80a6da2824", "bytes": 1835}, {"path": "flow/05-klayout-generateid/klayout-generateid.process_stats.json", "sha256": "3d17f2ca5d5a05d8082810ce94cc6863ea35919c21b5d89e9279a343a1a579e8", "bytes": 376}, {"path": "flow/05-klayout-generateid/runtime.txt", "sha256": "e199cbbf6c6ce7f1efa97bd7f5492169a4fd034f84cb064abd65b213417ea7f6", "bytes": 12}, {"path": "flow/05-klayout-generateid/state_in.json", "sha256": "2254cd58e3710831d92a333855187a3a77e6b6c9ef45008cd3208e08f0e1eee3", "bytes": 166}, {"path": "flow/05-klayout-generateid/state_out.json", "sha256": "09c1a7e22c549be58cb21192bc26ad4e07fc236a26547239e0a6adf0ec022181", "bytes": 166}, {"path": "flow/06-klayout-render/config.json", "sha256": "c4b976b632266de667387c1b1af941d4fbdc717d026b35e30b02ef69167973d0", "bytes": 12115}, {"path": "flow/06-klayout-render/klayout-render.log", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow/06-klayout-render/klayout-render.process_stats.json", "sha256": "0c7b2e1bdde23279fe914e995f9bb847aee8aa65eddc80f79e871a72a201a217", "bytes": 368}, {"path": "flow/06-klayout-render/runtime.txt", "sha256": "db1258c91c58daa19d795870b5244ba8dda5c48eee0b4c5efcb6c0e3a3d53e9a", "bytes": 12}, {"path": "flow/06-klayout-render/state_in.json", "sha256": "09c1a7e22c549be58cb21192bc26ad4e07fc236a26547239e0a6adf0ec022181", "bytes": 166}, {"path": "flow/06-klayout-render/state_out.json", "sha256": "dbda3437edbf4120129059e2eaadf1f2020215ca0fddfe97b628db929ae3266a", "bytes": 310}, {"path": "flow/07-klayout-density/config.json", "sha256": "2be96c630d433bfc644823780eea9015fffc7555865415ff5793b3e4a908079c", "bytes": 12196}, {"path": "flow/07-klayout-density/klayout-density.log", "sha256": "a6e725c1530344e263996a5fb802bbc18ed9d4cf063616d8b39bbd1c4aaadab6", "bytes": 11398}, {"path": "flow/07-klayout-density/klayout-density.process_stats.json", "sha256": "caa64bba0a1501238f34294e48e6ebac58d1ad0dfa81b56a26e4130786e94695", "bytes": 374}, {"path": "flow/07-klayout-density/reports/density.klayout.json", "sha256": "985cc131e7b4867a77403682d07e0a7345570015cfe8f148b96a80c5d63912f4", "bytes": 35}, {"path": "flow/07-klayout-density/runtime.txt", "sha256": "48431e8e2566396feabdac4095dae1f17d607570b58a009a6a68fada7897c273", "bytes": 12}, {"path": "flow/07-klayout-density/state_in.json", "sha256": "dbda3437edbf4120129059e2eaadf1f2020215ca0fddfe97b628db929ae3266a", "bytes": 310}, {"path": "flow/07-klayout-density/state_out.json", "sha256": "17ea8fd34c68bf5ce301639e91b235863a44bcea805b721963197c1dd6901fde", "bytes": 358}, {"path": "flow/07-klayout-density/xml_drc_report_to_json.log", "sha256": "3bcf612aebee78620e3adf6ce86d9bf59ea1b2cad857b6b43c50fe1262d405d0", "bytes": 45}, {"path": "flow/07-klayout-density/xml_drc_report_to_json.process_stats.json", "sha256": "a58693e2f5f46c5d7620878b907d3f94a8d14ae658e8050eed0ac3a41fc352ad", "bytes": 345}, {"path": "flow/08-checker-klayoutdensity/config.json", "sha256": "50d35ffecce8b9b6b6ee702c8c5e2dba589b5ef54997977f0ebca0112dae5bea", "bytes": 11464}, {"path": "flow/08-checker-klayoutdensity/runtime.txt", "sha256": "5dd108c20c1a7a6c4e3e775791ef6c39feb3e7d3e3b0bfea1d0d3b0ee8ff3cbe", "bytes": 12}, {"path": "flow/08-checker-klayoutdensity/state_in.json", "sha256": "17ea8fd34c68bf5ce301639e91b235863a44bcea805b721963197c1dd6901fde", "bytes": 358}, {"path": "flow/08-checker-klayoutdensity/state_out.json", "sha256": "17ea8fd34c68bf5ce301639e91b235863a44bcea805b721963197c1dd6901fde", "bytes": 358}, {"path": "flow/09-klayout-zeroareapolygons/config.json", "sha256": "03de3f7d0d96ebfd954c4bc52db409c3cad99a60a8cdc76e72b275a2957b401c", "bytes": 11877}, {"path": "flow/09-klayout-zeroareapolygons/klayout-zeroareapolygons.log", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow/09-klayout-zeroareapolygons/klayout-zeroareapolygons.process_stats.json", "sha256": "316d73519c5bd908a5725b191e020803921cbf32a854323b35e9a8e60254d4a4", "bytes": 371}, {"path": "flow/09-klayout-zeroareapolygons/reports/density.klayout.json", "sha256": "9c71ebb3d8550c70a6c54d7d0015f4ad5057c92a60415e00c19f0210a4e22cbf", "bytes": 1607}, {"path": "flow/09-klayout-zeroareapolygons/runtime.txt", "sha256": "ab2215a3c5247bc0524f50874efe52addd39b17c60998a5c62b4c42e8217273d", "bytes": 12}, {"path": "flow/09-klayout-zeroareapolygons/state_in.json", "sha256": "17ea8fd34c68bf5ce301639e91b235863a44bcea805b721963197c1dd6901fde", "bytes": 358}, {"path": "flow/09-klayout-zeroareapolygons/state_out.json", "sha256": "40919df3569939ee522a2a4f4eed41283f27b751c4e06cd89726c7b7bd15bede", "bytes": 407}, {"path": "flow/09-klayout-zeroareapolygons/xml_drc_report_to_json.log", "sha256": "c053120105c6f8695d73d28e61f4c1686f5f4e77d76539794f37c740e982f319", "bytes": 50}, {"path": "flow/09-klayout-zeroareapolygons/xml_drc_report_to_json.process_stats.json", "sha256": "f577218165a4d4287daa3ccb04402ad9eccec456953c01112c18fb04d4d8029c", "bytes": 359}, {"path": "flow/10-checker-klayoutzeroareapolygons/config.json", "sha256": "daf688d676b55b87eec09f3680dc849aaab2c4199e5c91206a2129bb0df83b84", "bytes": 11484}, {"path": "flow/10-checker-klayoutzeroareapolygons/runtime.txt", "sha256": "4e6d5685d00eae6d3785c34fef0d9816369fad1dd4bb97cf9b87eee9eb08aa4b", "bytes": 12}, {"path": "flow/10-checker-klayoutzeroareapolygons/state_in.json", "sha256": "40919df3569939ee522a2a4f4eed41283f27b751c4e06cd89726c7b7bd15bede", "bytes": 407}, {"path": "flow/10-checker-klayoutzeroareapolygons/state_out.json", "sha256": "40919df3569939ee522a2a4f4eed41283f27b751c4e06cd89726c7b7bd15bede", "bytes": 407}, {"path": "flow/11-klayout-antenna/config.json", "sha256": "20054f1d71f3f2e3840dddf0b86148d58878b3950eca68fe6997635a2512a735", "bytes": 12159}, {"path": "flow/11-klayout-antenna/klayout-antenna.log", "sha256": "dd05baacf820eefea24bdef64c262e0a44e170fdbb0d405a36cb656eaff230d2", "bytes": 14194}, {"path": "flow/11-klayout-antenna/klayout-antenna.process_stats.json", "sha256": "f57ab5daf3277529b8d6fe510275574bcde98345594c2a4e161e26f3503c783c", "bytes": 373}, {"path": "flow/11-klayout-antenna/reports/antenna.klayout.json", "sha256": "8d6289c9c1cc6c77dc9d3dac6ee7fd3d7d8c92d9f295984393db475ceecea0d4", "bytes": 659}, {"path": "flow/11-klayout-antenna/runtime.txt", "sha256": "2ead4ed7c02ac72e4cbbc13e7cb30a036b68af48d714366e46d8ccd97c4b1f49", "bytes": 12}, {"path": "flow/11-klayout-antenna/state_in.json", "sha256": "40919df3569939ee522a2a4f4eed41283f27b751c4e06cd89726c7b7bd15bede", "bytes": 407}, {"path": "flow/11-klayout-antenna/state_out.json", "sha256": "1fd1010acf8579e447b292b25eb01b3b4ef683fe5a4eff9c189479ed0bc72c2f", "bytes": 451}, {"path": "flow/11-klayout-antenna/xml_drc_report_to_json.log", "sha256": "26254726d4a247299fe7d8676612dc18541e96e27fed4de27f9c8eee8bc059cb", "bytes": 45}, {"path": "flow/11-klayout-antenna/xml_drc_report_to_json.process_stats.json", "sha256": "c2f89bd6514f8cd9a673755045251acc848d6966ad7dbb2fabf6ef50ceba5ddd", "bytes": 359}, {"path": "flow/12-checker-klayoutantenna/config.json", "sha256": "d74250e38dbffdcff2e08d99512203defd86fa86459e244dae8a5c087924eb1a", "bytes": 11464}, {"path": "flow/12-checker-klayoutantenna/runtime.txt", "sha256": "4e6d5685d00eae6d3785c34fef0d9816369fad1dd4bb97cf9b87eee9eb08aa4b", "bytes": 12}, {"path": "flow/12-checker-klayoutantenna/state_in.json", "sha256": "1fd1010acf8579e447b292b25eb01b3b4ef683fe5a4eff9c189479ed0bc72c2f", "bytes": 451}, {"path": "flow/12-checker-klayoutantenna/state_out.json", "sha256": "1fd1010acf8579e447b292b25eb01b3b4ef683fe5a4eff9c189479ed0bc72c2f", "bytes": 451}, {"path": "flow/13-magic-drc/config.json", "sha256": "16d31380fa5a90ace34cf41b43ffbbf9d7b7a005c5ccd1ae8cdb3da7790e5593", "bytes": 54032}, {"path": "flow/13-magic-drc/magic-drc.log", "sha256": "e3e380cce3d99c5e01e1da6c99489175b502a87638a650c74d98fcfc91785b25", "bytes": 169386}, {"path": "flow/13-magic-drc/magic-drc.process_stats.json", "sha256": "19a4d9c533209ad36a3668a41ca95060f1ecb9925774680cfcb1b296838d0fc3", "bytes": 368}, {"path": "flow/13-magic-drc/reports/drc.magic.rpt", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow/13-magic-drc/runtime.txt", "sha256": "6a14d006e6614688dbfb308691bd9b48e8cbdea09b0a4fa800892fa73d7c1ba1", "bytes": 12}, {"path": "flow/13-magic-drc/state_in.json", "sha256": "1fd1010acf8579e447b292b25eb01b3b4ef683fe5a4eff9c189479ed0bc72c2f", "bytes": 451}, {"path": "flow/13-magic-drc/state_out.json", "sha256": "6b510ff13a0e94877aca61097b7e451379690e71d45fd9e77de5baa0ba41d752", "bytes": 489}, {"path": "flow/14-checker-magicdrc/config.json", "sha256": "5f1e4a23a5d2fd4ea0f0a57bdc85824adc56a45272d78f796a527b0d7846196d", "bytes": 11453}, {"path": "flow/14-checker-magicdrc/runtime.txt", "sha256": "4e6d5685d00eae6d3785c34fef0d9816369fad1dd4bb97cf9b87eee9eb08aa4b", "bytes": 12}, {"path": "flow/14-checker-magicdrc/state_in.json", "sha256": "6b510ff13a0e94877aca61097b7e451379690e71d45fd9e77de5baa0ba41d752", "bytes": 489}, {"path": "flow/14-checker-magicdrc/state_out.json", "sha256": "6b510ff13a0e94877aca61097b7e451379690e71d45fd9e77de5baa0ba41d752", "bytes": 489}, {"path": "flow/15-klayout-drc/config.json", "sha256": "9209234b1afd2ce5944af3a8b828de2e03cfe521cebbdde3a412643c92b73182", "bytes": 12196}, {"path": "flow/15-klayout-drc/klayout-drc.log", "sha256": "8e591b26fbcced26a03468bfd0a0b749256ffa1afac4e7b1c7b23e92ca8e4b9a", "bytes": 97336}, {"path": "flow/15-klayout-drc/klayout-drc.process_stats.json", "sha256": "c2891677905fcb80404011072da75a858dcce74e2323478aacae89ff520d7aa2", "bytes": 370}, {"path": "flow/15-klayout-drc/reports/drc.klayout.json", "sha256": "be4a22934d1d372083b56a2061f9cdad2d6324ef070bf9850de2423ac799bd99", "bytes": 14310}, {"path": "flow/15-klayout-drc/runtime.txt", "sha256": "cb494b86072b64833ea49ea374723b79bfab1d8f07b29ea5c67bff26914bb71b", "bytes": 12}, {"path": "flow/15-klayout-drc/state_in.json", "sha256": "6b510ff13a0e94877aca61097b7e451379690e71d45fd9e77de5baa0ba41d752", "bytes": 489}, {"path": "flow/15-klayout-drc/state_out.json", "sha256": "5572de2362345edde1b66988866094c5431c889a8fa3afc45d85df6681a4b8f4", "bytes": 529}, {"path": "flow/15-klayout-drc/xml_drc_report_to_json.log", "sha256": "d145c58244c876c4aca168707ecf2096ffe222eb25210e8ed44702961da6082a", "bytes": 41}, {"path": "flow/15-klayout-drc/xml_drc_report_to_json.process_stats.json", "sha256": "b11c8728e7d98623a52d92a9f46d7b5b1bce9339a7bdc19ed8959eb4c911a567", "bytes": 359}, {"path": "flow/16-checker-klayoutdrc/config.json", "sha256": "063905d56068cb5535f88b20014e47432d30a6b9fed898b93f3a6560a53ece34", "bytes": 11456}, {"path": "flow/16-checker-klayoutdrc/runtime.txt", "sha256": "4e6d5685d00eae6d3785c34fef0d9816369fad1dd4bb97cf9b87eee9eb08aa4b", "bytes": 12}, {"path": "flow/16-checker-klayoutdrc/state_in.json", "sha256": "5572de2362345edde1b66988866094c5431c889a8fa3afc45d85df6681a4b8f4", "bytes": 529}, {"path": "flow/16-checker-klayoutdrc/state_out.json", "sha256": "5572de2362345edde1b66988866094c5431c889a8fa3afc45d85df6681a4b8f4", "bytes": 529}, {"path": "flow/17-klayout-writelayout/config.json", "sha256": "54f889bfd6052e610c4a04d0c33001afdd76b88f9a24a6fa08aafe88444ea9cf", "bytes": 11457}, {"path": "flow/17-klayout-writelayout/runtime.txt", "sha256": "5dd108c20c1a7a6c4e3e775791ef6c39feb3e7d3e3b0bfea1d0d3b0ee8ff3cbe", "bytes": 12}, {"path": "flow/17-klayout-writelayout/state_in.json", "sha256": "5572de2362345edde1b66988866094c5431c889a8fa3afc45d85df6681a4b8f4", "bytes": 529}, {"path": "flow/17-klayout-writelayout/state_out.json", "sha256": "5572de2362345edde1b66988866094c5431c889a8fa3afc45d85df6681a4b8f4", "bytes": 529}, {"path": "flow/error.log", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow/final/metrics.json", "sha256": "6c3a79b2fcd586e74d2ec512994da1d45bf4b676331a2c46a96dbd2ad8c3fbab", "bytes": 197}, {"path": "flow/flow.log", "sha256": "9fe99e00ef6ea3d12bd34b36a92f83e4696908a48af6ef3c8aaae3358bc9836a", "bytes": 4912}, {"path": "flow/resolved.json", "sha256": "4dc723efae03a69682c2c56e3e83e4f550f1df66a8103568f99a6bb16c3dd395", "bytes": 56150}, {"path": "flow/warning.log", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow-files.txt", "sha256": "9e3a168450d54863168097398bcd4b591ab01d39e214985466fd9f1ed2aa363d", "bytes": 5862}, {"path": "harness.log", "sha256": "38ca9fe1ccc17c352c9d22ca7c4b14c97c0b65c55ca5f614779a081ca5763114", "bytes": 2453}, {"path": "phases.txt", "sha256": "c57749a7e794b912a11e18d8e5a5824a2284905223569c200a96d441245c4693", "bytes": 409}, {"path": "precheck.json", "sha256": "ef7049e5e7504c92bb40556792614c4f1ddf21f08ffb541e20fb4b0e7e55b636", "bytes": 4300}, {"path": "run.json", "sha256": "949fec82a867ac3e04835754f17398eb2b048ecb82b2b85eb2236b769434f1de", "bytes": 620}, {"path": "status.json", "sha256": "fac00913d0eef2b67cc303e17f833c630076ac6f740f644f72de3648c3b43765", "bytes": 537}, {"path": "tools.json", "sha256": "c8862097bbfdec6f7dee747c72a0a03a5e4032ea48ee441fb4bb10db258bed59", "bytes": 703}]

# 20261208-135930-1072d1f-a4-signoff

**Status**: pass

## Created (UTC)

- "2026-12-08T13:59:30+00:00"

## Repo commit

- "1072d1ff82e26961853afb2d7f0e045ee5610741"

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

- "ba6a674c869a27e91cbdf0f42cf657ac4806151affc3979555dd861bc4003e4b"

## Job

- **group**: ws3-precheck-a4-signoff
- **shard**: s00
- **state**: done
- **ok**: true
- **exit_code**: 0
- **failure_reason**: null
- **wall_seconds**: 2989
- **instance_type**: r7i.8xlarge
- **image_id**: EC2_IMAGE_1
- **retry_count**: 0
- **started_at**: 2026-12-08T13:03:47Z
- **outputs**:
  - **found**: ["precheck/out"]
  - **missing**: []

## Input

- **bytes**: 178879296
- **name**: a4-signoff.gds
- **sha256**: 46b909466ce211a3b8b1f3ce5208d7458e6a4b25005b8821e91abfa76dd4b5bf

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
- **fetch the PDK (open_pdks 90e033ba34bd5ee3091c8ea0d61c04c5f038fd74)**: 60
- **install nix 2.28.4**: 15
- **precheck a4-signoff.gds id=FFFFFFFF threads=4 workers=8 cob=1**: 2910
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

- "RUN_2026-12-08_13-05-06"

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

- [{"path": "console.log", "sha256": "f31cffe6399fe6591974eb5c0799a226b2a6965d4011bbee9d3086f298eb5e61", "bytes": 585334}, {"path": "flow/01-klayout-readlayout/config.json", "sha256": "15b15ab38d3770ca1e8d9fd4f9ad5b397c1d057777e7deabe45e4ddd283eb68a", "bytes": 11363}, {"path": "flow/01-klayout-readlayout/klayout-readlayout.log", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow/01-klayout-readlayout/klayout-readlayout.process_stats.json", "sha256": "e8182b9643d57c749470cb21d43cad762b87c71143a42a4d9b977371d08107ed", "bytes": 376}, {"path": "flow/01-klayout-readlayout/runtime.txt", "sha256": "7f41d7a21be99faa6e5111a0689a4b5eb5288b85245cb0799b9f6c556a952754", "bytes": 12}, {"path": "flow/01-klayout-readlayout/state_in.json", "sha256": "8bbbb272fcbae1f9f875f02f7fae97bb73751ce58d1f651e21b7928aaf9cee9d", "bytes": 21}, {"path": "flow/01-klayout-readlayout/state_out.json", "sha256": "8ea7e5021f95c68dfff4d79c05183df5f44de505103e0000e14836cde622720c", "bytes": 162}, {"path": "flow/02-klayout-checktoplevel/config.json", "sha256": "0233a9de8adca0619f4a730fb526ee14de1c968761f878d5b379eb53ec9621fc", "bytes": 11690}, {"path": "flow/02-klayout-checktoplevel/klayout-checktoplevel.log", "sha256": "6b8cca3c5787718439f83772ee053688ff14d382a1aedadeb517be13d1705c28", "bytes": 177}, {"path": "flow/02-klayout-checktoplevel/klayout-checktoplevel.process_stats.json", "sha256": "978b506d3538c91be0c8b9b4ef51931258a54c65a3f400c5f8143305607f10c2", "bytes": 376}, {"path": "flow/02-klayout-checktoplevel/runtime.txt", "sha256": "e56822e6f7ee0b6f20e3a5081977aba7496741aa6a33bdc13f8aae9d6d281eaa", "bytes": 12}, {"path": "flow/02-klayout-checktoplevel/state_in.json", "sha256": "8ea7e5021f95c68dfff4d79c05183df5f44de505103e0000e14836cde622720c", "bytes": 162}, {"path": "flow/02-klayout-checktoplevel/state_out.json", "sha256": "8ea7e5021f95c68dfff4d79c05183df5f44de505103e0000e14836cde622720c", "bytes": 162}, {"path": "flow/03-klayout-checksize/config.json", "sha256": "5fbb56ce2fdc22777b340c95c7632520280ff3806b152c6028cf69f101aa784e", "bytes": 11316}, {"path": "flow/03-klayout-checksize/klayout-checksize.log", "sha256": "044bfe1854e73877262598d84a95b90f126f0377f375e28c96c221ce497e7154", "bytes": 170}, {"path": "flow/03-klayout-checksize/klayout-checksize.process_stats.json", "sha256": "2e342acd69709ae00fe9418ed37f9c821ba40ebe938442022d62365d3d238783", "bytes": 362}, {"path": "flow/03-klayout-checksize/runtime.txt", "sha256": "d02e6644cdd0985074ea4410d5019a4268ba06fbc3d268f89bff2be05ee6a336", "bytes": 12}, {"path": "flow/03-klayout-checksize/state_in.json", "sha256": "8ea7e5021f95c68dfff4d79c05183df5f44de505103e0000e14836cde622720c", "bytes": 162}, {"path": "flow/03-klayout-checksize/state_out.json", "sha256": "8ea7e5021f95c68dfff4d79c05183df5f44de505103e0000e14836cde622720c", "bytes": 162}, {"path": "flow/04-klayout-checkpadmask/config.json", "sha256": "2f492b08b4e5119416e7cac0a4992af198b66c8b5229cdf634c09ebdf342e675", "bytes": 11319}, {"path": "flow/04-klayout-checkpadmask/klayout-checkpadmask.log", "sha256": "ef2dea1290a4eb4acb959f770099de17f6c0f99c4fd67c4f3afb80937945edad", "bytes": 27}, {"path": "flow/04-klayout-checkpadmask/klayout-checkpadmask.process_stats.json", "sha256": "339e358161886b48f7eb8249669b0ef6d9bad4b8d1c90418a9664845b734ca5d", "bytes": 374}, {"path": "flow/04-klayout-checkpadmask/runtime.txt", "sha256": "80da34c1d96458a2fcb22038b8772c6bf696726694efd67998c9040165078017", "bytes": 12}, {"path": "flow/04-klayout-checkpadmask/state_in.json", "sha256": "8ea7e5021f95c68dfff4d79c05183df5f44de505103e0000e14836cde622720c", "bytes": 162}, {"path": "flow/04-klayout-checkpadmask/state_out.json", "sha256": "8ea7e5021f95c68dfff4d79c05183df5f44de505103e0000e14836cde622720c", "bytes": 162}, {"path": "flow/05-klayout-generateid/config.json", "sha256": "b078aeb9b143c0fe6154d8c3a279516fa3df96aa3fbfc0403019747636b854e0", "bytes": 11317}, {"path": "flow/05-klayout-generateid/klayout-generateid.log", "sha256": "79fd3dc1f0c441ee253d170b1ec798196baf6ac31c67d0f95b98ab80a6da2824", "bytes": 1835}, {"path": "flow/05-klayout-generateid/klayout-generateid.process_stats.json", "sha256": "01b843e8a560e808cde90ef47594aa3c9eca833da2ac9272646a4899420bd332", "bytes": 376}, {"path": "flow/05-klayout-generateid/runtime.txt", "sha256": "80b4455d57236fa5a76bf244d234d491428961eca02ec1cf5b9f765f6dd8b7a7", "bytes": 12}, {"path": "flow/05-klayout-generateid/state_in.json", "sha256": "8ea7e5021f95c68dfff4d79c05183df5f44de505103e0000e14836cde622720c", "bytes": 162}, {"path": "flow/05-klayout-generateid/state_out.json", "sha256": "1011b315e779dbef16345d3740b98a56f8bb6538b60940e112ad1b6c5a63c883", "bytes": 162}, {"path": "flow/06-klayout-render/config.json", "sha256": "bb3443a45e7f79b35d0f9233aa09dd19e89f4d446194e9b7488d5f005d845351", "bytes": 11931}, {"path": "flow/06-klayout-render/klayout-render.log", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow/06-klayout-render/klayout-render.process_stats.json", "sha256": "83dbbe251b24b07c2ebe876068f10c9a63925741859febc5bc0ea285043a7516", "bytes": 368}, {"path": "flow/06-klayout-render/runtime.txt", "sha256": "b57d4b80916b5250d5d8e3954f25ecd53a117b61a144c18b5f424ca4f5a79c56", "bytes": 12}, {"path": "flow/06-klayout-render/state_in.json", "sha256": "1011b315e779dbef16345d3740b98a56f8bb6538b60940e112ad1b6c5a63c883", "bytes": 162}, {"path": "flow/06-klayout-render/state_out.json", "sha256": "a2a6dc40f09ad69dcad59bffe54eba5ea814460933ed491b2663ae340ab0c8e5", "bytes": 302}, {"path": "flow/07-klayout-density/config.json", "sha256": "972171ceaab9215d3d82b7af982d23f56a0a94d6dba010878ee2ff1a5a64aab3", "bytes": 12008}, {"path": "flow/07-klayout-density/klayout-density.log", "sha256": "228d9b0afcc7a7e3b8d9d35367e87de50c621f0220a866ce28c888b2b6906d14", "bytes": 11396}, {"path": "flow/07-klayout-density/klayout-density.process_stats.json", "sha256": "559fe9e5f1ec62d1d27a43de55b399ad10570d6f99cb0c30ae381337f420321e", "bytes": 370}, {"path": "flow/07-klayout-density/reports/density.klayout.json", "sha256": "985cc131e7b4867a77403682d07e0a7345570015cfe8f148b96a80c5d63912f4", "bytes": 35}, {"path": "flow/07-klayout-density/runtime.txt", "sha256": "2aa674f86cc13951077e5cf61285bd4f9d5910fd44dc85399819f40fd21df4b6", "bytes": 12}, {"path": "flow/07-klayout-density/state_in.json", "sha256": "a2a6dc40f09ad69dcad59bffe54eba5ea814460933ed491b2663ae340ab0c8e5", "bytes": 302}, {"path": "flow/07-klayout-density/state_out.json", "sha256": "4414cd5c7f786cfedeeace84664039cdf47724ea74d1cf8159633ecaae91be1e", "bytes": 350}, {"path": "flow/07-klayout-density/xml_drc_report_to_json.log", "sha256": "3bcf612aebee78620e3adf6ce86d9bf59ea1b2cad857b6b43c50fe1262d405d0", "bytes": 45}, {"path": "flow/07-klayout-density/xml_drc_report_to_json.process_stats.json", "sha256": "5245302a8c082d1bf51267baa77dd947e4be65b7397cbd293c538ee37c04080b", "bytes": 372}, {"path": "flow/08-checker-klayoutdensity/config.json", "sha256": "4da240b168c57dd7149b3d3b909672dfdd8c507831f0a14159794f88ef58161e", "bytes": 11292}, {"path": "flow/08-checker-klayoutdensity/runtime.txt", "sha256": "5dd108c20c1a7a6c4e3e775791ef6c39feb3e7d3e3b0bfea1d0d3b0ee8ff3cbe", "bytes": 12}, {"path": "flow/08-checker-klayoutdensity/state_in.json", "sha256": "4414cd5c7f786cfedeeace84664039cdf47724ea74d1cf8159633ecaae91be1e", "bytes": 350}, {"path": "flow/08-checker-klayoutdensity/state_out.json", "sha256": "4414cd5c7f786cfedeeace84664039cdf47724ea74d1cf8159633ecaae91be1e", "bytes": 350}, {"path": "flow/09-klayout-zeroareapolygons/config.json", "sha256": "dd3d590644362d58bd5f20ec69e258232d96713b03dd80e8dc6884918778681b", "bytes": 11693}, {"path": "flow/09-klayout-zeroareapolygons/klayout-zeroareapolygons.log", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow/09-klayout-zeroareapolygons/klayout-zeroareapolygons.process_stats.json", "sha256": "32f73bdbf15b130c0f3af177b104510ec00e45ed735f330ba8c0ca6d8982abdf", "bytes": 371}, {"path": "flow/09-klayout-zeroareapolygons/reports/density.klayout.json", "sha256": "e31e6905309a5b03e279469321b8f252c943d05ef819152d3a503f81c3f22a23", "bytes": 1581}, {"path": "flow/09-klayout-zeroareapolygons/runtime.txt", "sha256": "6e2db051f6930ca2c4c1b0086eea9b73be67aaf0c9560854eb644286b8751591", "bytes": 12}, {"path": "flow/09-klayout-zeroareapolygons/state_in.json", "sha256": "4414cd5c7f786cfedeeace84664039cdf47724ea74d1cf8159633ecaae91be1e", "bytes": 350}, {"path": "flow/09-klayout-zeroareapolygons/state_out.json", "sha256": "5642a04f98ad3a051349318edc0d7a8defee5aed8d7f26c78a20da4d4cd4a4cc", "bytes": 399}, {"path": "flow/09-klayout-zeroareapolygons/xml_drc_report_to_json.log", "sha256": "c053120105c6f8695d73d28e61f4c1686f5f4e77d76539794f37c740e982f319", "bytes": 50}, {"path": "flow/09-klayout-zeroareapolygons/xml_drc_report_to_json.process_stats.json", "sha256": "affa96af3540895133845936764d0e99436715af86cf7b6f05316cdff926f3b8", "bytes": 371}, {"path": "flow/10-checker-klayoutzeroareapolygons/config.json", "sha256": "5aed97caa0a48ae374a05e3b7a401ff7a0dc3daf49a4a03a99ae29d13af0ac4f", "bytes": 11312}, {"path": "flow/10-checker-klayoutzeroareapolygons/runtime.txt", "sha256": "5dd108c20c1a7a6c4e3e775791ef6c39feb3e7d3e3b0bfea1d0d3b0ee8ff3cbe", "bytes": 12}, {"path": "flow/10-checker-klayoutzeroareapolygons/state_in.json", "sha256": "5642a04f98ad3a051349318edc0d7a8defee5aed8d7f26c78a20da4d4cd4a4cc", "bytes": 399}, {"path": "flow/10-checker-klayoutzeroareapolygons/state_out.json", "sha256": "5642a04f98ad3a051349318edc0d7a8defee5aed8d7f26c78a20da4d4cd4a4cc", "bytes": 399}, {"path": "flow/11-klayout-antenna/config.json", "sha256": "e05b0b7ec9533f2a17ee02b17e11962eec11535e6e80817c2d0e2e213bdffb6a", "bytes": 11971}, {"path": "flow/11-klayout-antenna/klayout-antenna.log", "sha256": "1391f1df9c88c560358b7359af2186bd1cbdd48d905363b0234f6867c789a60e", "bytes": 14199}, {"path": "flow/11-klayout-antenna/klayout-antenna.process_stats.json", "sha256": "9bd9ae84bc9f78a91d3481a92824037e0fa103984e1f663cf48777bcccb0727a", "bytes": 370}, {"path": "flow/11-klayout-antenna/reports/antenna.klayout.json", "sha256": "5156c1f39453297d8adcc426452f701e40e506c505782d41e6ff98895fda04e2", "bytes": 659}, {"path": "flow/11-klayout-antenna/runtime.txt", "sha256": "a802655f73bde3edb9ada6a2c38a5365699ffcb0c67af1ba27459d992b530ad4", "bytes": 12}, {"path": "flow/11-klayout-antenna/state_in.json", "sha256": "5642a04f98ad3a051349318edc0d7a8defee5aed8d7f26c78a20da4d4cd4a4cc", "bytes": 399}, {"path": "flow/11-klayout-antenna/state_out.json", "sha256": "57d031329847b46354c359ab4bd2cfb36b06e451db73afbf33c28bf9ae4cb318", "bytes": 443}, {"path": "flow/11-klayout-antenna/xml_drc_report_to_json.log", "sha256": "26254726d4a247299fe7d8676612dc18541e96e27fed4de27f9c8eee8bc059cb", "bytes": 45}, {"path": "flow/11-klayout-antenna/xml_drc_report_to_json.process_stats.json", "sha256": "814a7bc230c013921da8fad193c19ad4b0002eb07ab997c42a52fb1eae775567", "bytes": 371}, {"path": "flow/12-checker-klayoutantenna/config.json", "sha256": "99b0fe35d43e7b2fcc2331d34257e7021c2ed6be8d6fc5a24b5b664223ba412c", "bytes": 11292}, {"path": "flow/12-checker-klayoutantenna/runtime.txt", "sha256": "5dd108c20c1a7a6c4e3e775791ef6c39feb3e7d3e3b0bfea1d0d3b0ee8ff3cbe", "bytes": 12}, {"path": "flow/12-checker-klayoutantenna/state_in.json", "sha256": "57d031329847b46354c359ab4bd2cfb36b06e451db73afbf33c28bf9ae4cb318", "bytes": 443}, {"path": "flow/12-checker-klayoutantenna/state_out.json", "sha256": "57d031329847b46354c359ab4bd2cfb36b06e451db73afbf33c28bf9ae4cb318", "bytes": 443}, {"path": "flow/13-magic-drc/config.json", "sha256": "62f7ca81489039f51b7252cc61641a463a138da89031a74edf2b45783188fa88", "bytes": 52932}, {"path": "flow/13-magic-drc/magic-drc.log", "sha256": "504c201d67b1dd781a5b2acafdbedda91429b24ee1cad63a5a8b46fce7ea7c2c", "bytes": 193418}, {"path": "flow/13-magic-drc/magic-drc.process_stats.json", "sha256": "7f04b97e0b6d817f781a2c3582d2425581509ea4a1a2b8a19401c6ac0b24ad4a", "bytes": 368}, {"path": "flow/13-magic-drc/reports/drc.magic.rpt", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow/13-magic-drc/runtime.txt", "sha256": "cf13307b3285488d5e712639eb12b4f925f852755c48b6c08cf34bf92c99d37b", "bytes": 12}, {"path": "flow/13-magic-drc/state_in.json", "sha256": "57d031329847b46354c359ab4bd2cfb36b06e451db73afbf33c28bf9ae4cb318", "bytes": 443}, {"path": "flow/13-magic-drc/state_out.json", "sha256": "b6144133df519527e46fd47ad9929c02b656d499370c47e51eb43531fae11b46", "bytes": 481}, {"path": "flow/14-checker-magicdrc/config.json", "sha256": "1a81ad8052b0c3b50d64f16a981ec03e0436bbd709b9fdc802f7d4cb6f7f996b", "bytes": 11281}, {"path": "flow/14-checker-magicdrc/runtime.txt", "sha256": "9ad84bebefa7b9431be40a34856fcc6acfa1c62102890023e029fdf6451e6859", "bytes": 12}, {"path": "flow/14-checker-magicdrc/state_in.json", "sha256": "b6144133df519527e46fd47ad9929c02b656d499370c47e51eb43531fae11b46", "bytes": 481}, {"path": "flow/14-checker-magicdrc/state_out.json", "sha256": "b6144133df519527e46fd47ad9929c02b656d499370c47e51eb43531fae11b46", "bytes": 481}, {"path": "flow/15-klayout-drc/config.json", "sha256": "9613bc98a3fc3e75818ed856ad0be659f0a921de5d3a86d582f1dd4194f62f7c", "bytes": 12008}, {"path": "flow/15-klayout-drc/klayout-drc.log", "sha256": "c9701a16af3f989943e82430cbf12c0661756cae92830b48ee3b2e6e98967026", "bytes": 97328}, {"path": "flow/15-klayout-drc/klayout-drc.process_stats.json", "sha256": "41775d6ce339e1cf5f8a7673a5a18c873cd05a70758ea254ca53fe63afdb2065", "bytes": 370}, {"path": "flow/15-klayout-drc/reports/drc.klayout.json", "sha256": "2bc7d569e99e3e32483e7acfdfd44ff6f5400e8e9666eb6a47e00d04cdcf54b5", "bytes": 14310}, {"path": "flow/15-klayout-drc/runtime.txt", "sha256": "47e107bb973e2c0e91c987811867d60d0d243558f1bfff8de80f4f97e754019d", "bytes": 12}, {"path": "flow/15-klayout-drc/state_in.json", "sha256": "b6144133df519527e46fd47ad9929c02b656d499370c47e51eb43531fae11b46", "bytes": 481}, {"path": "flow/15-klayout-drc/state_out.json", "sha256": "54b1fbe2175c7abec2b58aff663802ecb073f9d1d88bd590cee5325bf30c8cff", "bytes": 521}, {"path": "flow/15-klayout-drc/xml_drc_report_to_json.log", "sha256": "d145c58244c876c4aca168707ecf2096ffe222eb25210e8ed44702961da6082a", "bytes": 41}, {"path": "flow/15-klayout-drc/xml_drc_report_to_json.process_stats.json", "sha256": "814a7bc230c013921da8fad193c19ad4b0002eb07ab997c42a52fb1eae775567", "bytes": 371}, {"path": "flow/16-checker-klayoutdrc/config.json", "sha256": "af47d7eed63d012fb6d37fb3269f4a4e0fd00643133067e4e2563514b468cb50", "bytes": 11284}, {"path": "flow/16-checker-klayoutdrc/runtime.txt", "sha256": "5dd108c20c1a7a6c4e3e775791ef6c39feb3e7d3e3b0bfea1d0d3b0ee8ff3cbe", "bytes": 12}, {"path": "flow/16-checker-klayoutdrc/state_in.json", "sha256": "54b1fbe2175c7abec2b58aff663802ecb073f9d1d88bd590cee5325bf30c8cff", "bytes": 521}, {"path": "flow/16-checker-klayoutdrc/state_out.json", "sha256": "54b1fbe2175c7abec2b58aff663802ecb073f9d1d88bd590cee5325bf30c8cff", "bytes": 521}, {"path": "flow/17-klayout-writelayout/config.json", "sha256": "665a9a411cadd30b91fc90f45073fb69425f9f1d1303674a03d3df5cc5023f25", "bytes": 11285}, {"path": "flow/17-klayout-writelayout/runtime.txt", "sha256": "5dd108c20c1a7a6c4e3e775791ef6c39feb3e7d3e3b0bfea1d0d3b0ee8ff3cbe", "bytes": 12}, {"path": "flow/17-klayout-writelayout/state_in.json", "sha256": "54b1fbe2175c7abec2b58aff663802ecb073f9d1d88bd590cee5325bf30c8cff", "bytes": 521}, {"path": "flow/17-klayout-writelayout/state_out.json", "sha256": "54b1fbe2175c7abec2b58aff663802ecb073f9d1d88bd590cee5325bf30c8cff", "bytes": 521}, {"path": "flow/error.log", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow/final/metrics.json", "sha256": "6c3a79b2fcd586e74d2ec512994da1d45bf4b676331a2c46a96dbd2ad8c3fbab", "bytes": 197}, {"path": "flow/flow.log", "sha256": "fbdb32e504c1f927f99683e0747eb8203453d1551fff09baa161e2c92ef9a698", "bytes": 4901}, {"path": "flow/resolved.json", "sha256": "102853f075ca81e380c408652568aaebbd98e66bb6d0af035fb3c0f53c80ad75", "bytes": 55019}, {"path": "flow/warning.log", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow-files.txt", "sha256": "52c4e8ef31432f3c044cf1814fd6fd2b1d98ef5ce15de6134934eece9171b2a2", "bytes": 5861}, {"path": "harness.log", "sha256": "410048a513a72ba5069e6505b7f2a5abefbd4c92baa6bf9f360df19fe60c9df8", "bytes": 2445}, {"path": "phases.txt", "sha256": "1dc680709fecc892c5e81e474c2f35a201ecbf60091646f54e43ae56f3f731b2", "bytes": 406}, {"path": "precheck.json", "sha256": "0311259388511f76dcbf408abd106cde54b547e4ae94d1f4ea269af41c864ec0", "bytes": 4293}, {"path": "run.json", "sha256": "c91491ac67037bcc006622c8d6e71c5414887bd0a0d8c5c6654dfa96c7ded3b8", "bytes": 620}, {"path": "status.json", "sha256": "5dd3361e02c9d65e3939298729b071884c620d282df7c553067c5a6d967a2808", "bytes": 529}, {"path": "tools.json", "sha256": "c8862097bbfdec6f7dee747c72a0a03a5e4032ea48ee441fb4bb10db258bed59", "bytes": 703}]

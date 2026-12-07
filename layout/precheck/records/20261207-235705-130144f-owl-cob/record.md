# 20261207-235705-130144f-owl-cob

**Status**: pass

## Created (UTC)

- "2026-12-07T23:57:05+00:00"

## Repo commit

- "130144f41e5f24473b67120c395d3a7c18c363ae"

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

- "2f391c07c7478fe6698efb0a6fdcd3824932fb3768c008cc16cf90c62c770169"

## Job

- **group**: ws3-precheck-20261207T220128Z
- **shard**: s00
- **state**: done
- **ok**: true
- **exit_code**: 0
- **failure_reason**: null
- **wall_seconds**: 6758
- **instance_type**: m7i.4xlarge
- **image_id**: EC2_IMAGE_1
- **retry_count**: 0
- **started_at**: 2026-12-07T22:03:55Z
- **outputs**:
  - **found**: ["precheck/out"]
  - **missing**: []

## Input

- **bytes**: 172040716
- **name**: owl-cob.gds
- **sha256**: 37ce8659ec564ce7ebf3eb532943cef81b8fe04d2332f29a0e7bf36bab93a6ed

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
- **fetch the PDK (open_pdks 90e033ba34bd5ee3091c8ea0d61c04c5f038fd74)**: 69
- **install nix 2.28.4**: 12
- **precheck owl-cob.gds id=FFFFFFFF threads=2 workers=8 cob=1**: 6675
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

- "RUN_2026-12-07_22-05-19"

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

- [{"path": "console.log", "sha256": "31662dcc295904a2fdf69898de77fec849f52c890e6da17e9635eb8ef924019e", "bytes": 492793}, {"path": "flow/01-klayout-readlayout/config.json", "sha256": "aaa853e8b3af728bdca28943c3780fb8e3dbee246b44b996d2eded490b8e8b45", "bytes": 11624}, {"path": "flow/01-klayout-readlayout/klayout-readlayout.log", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow/01-klayout-readlayout/klayout-readlayout.process_stats.json", "sha256": "b5b396b41db990d807932f51dcc8d5f9323e462bc9c3d8c8f6025d1394f4c062", "bytes": 376}, {"path": "flow/01-klayout-readlayout/runtime.txt", "sha256": "0a27439e3408a1c6373bba7ca84e7c7749e6d3a3d8aff1173bbfbae444978f7b", "bytes": 12}, {"path": "flow/01-klayout-readlayout/state_in.json", "sha256": "8bbbb272fcbae1f9f875f02f7fae97bb73751ce58d1f651e21b7928aaf9cee9d", "bytes": 21}, {"path": "flow/01-klayout-readlayout/state_out.json", "sha256": "ddff122d561a33d6f041e1bfc755115e2dff393a2b742428764f159c6b28ce8e", "bytes": 168}, {"path": "flow/02-klayout-checktoplevel/config.json", "sha256": "dbdf1b2f33644516dc7e7420021ba1483c17569abcd3e152d42f4e1928322730", "bytes": 11966}, {"path": "flow/02-klayout-checktoplevel/klayout-checktoplevel.log", "sha256": "be7e17e82e396410a5fa62d0d0eadbd166d728401e1014b4b566d568b2c1a9d7", "bytes": 183}, {"path": "flow/02-klayout-checktoplevel/klayout-checktoplevel.process_stats.json", "sha256": "db3267e39953623254e382fe2dcf2e2b53252fac732b3c0c44d16e0eb5452ea1", "bytes": 376}, {"path": "flow/02-klayout-checktoplevel/runtime.txt", "sha256": "6be463aee4f9c59fd7a3146e47698f3d301f1ee56035e0f40e125f24b4ba9290", "bytes": 12}, {"path": "flow/02-klayout-checktoplevel/state_in.json", "sha256": "ddff122d561a33d6f041e1bfc755115e2dff393a2b742428764f159c6b28ce8e", "bytes": 168}, {"path": "flow/02-klayout-checktoplevel/state_out.json", "sha256": "ddff122d561a33d6f041e1bfc755115e2dff393a2b742428764f159c6b28ce8e", "bytes": 168}, {"path": "flow/03-klayout-checksize/config.json", "sha256": "31f70c248962b8230eb54fca6f0753156dbbe0ec63d588340d3a46eaa3953704", "bytes": 11574}, {"path": "flow/03-klayout-checksize/klayout-checksize.log", "sha256": "044bfe1854e73877262598d84a95b90f126f0377f375e28c96c221ce497e7154", "bytes": 170}, {"path": "flow/03-klayout-checksize/klayout-checksize.process_stats.json", "sha256": "34328f8552f26b8689b30db2e088c0010f6f45e1bc81ba954874b04850653503", "bytes": 351}, {"path": "flow/03-klayout-checksize/runtime.txt", "sha256": "1f8f5ff98e312e9a38636e32b8079446e4184b5abe06bf69f1b21d61355cb04f", "bytes": 12}, {"path": "flow/03-klayout-checksize/state_in.json", "sha256": "ddff122d561a33d6f041e1bfc755115e2dff393a2b742428764f159c6b28ce8e", "bytes": 168}, {"path": "flow/03-klayout-checksize/state_out.json", "sha256": "ddff122d561a33d6f041e1bfc755115e2dff393a2b742428764f159c6b28ce8e", "bytes": 168}, {"path": "flow/04-klayout-checkpadmask/config.json", "sha256": "4847f65c68696dfe369773c8deecffe3636b55eb056397baee94a2f082c485df", "bytes": 11577}, {"path": "flow/04-klayout-checkpadmask/klayout-checkpadmask.log", "sha256": "ef2dea1290a4eb4acb959f770099de17f6c0f99c4fd67c4f3afb80937945edad", "bytes": 27}, {"path": "flow/04-klayout-checkpadmask/klayout-checkpadmask.process_stats.json", "sha256": "687c47e35923e25797a9c7004cf5dcb73ee79b673ff1e50d80f53b8d736a46d2", "bytes": 374}, {"path": "flow/04-klayout-checkpadmask/runtime.txt", "sha256": "edca39f3d87fb6c8284ff5734584266f2b0f3c14e040b0dddde6196c8201e38e", "bytes": 12}, {"path": "flow/04-klayout-checkpadmask/state_in.json", "sha256": "ddff122d561a33d6f041e1bfc755115e2dff393a2b742428764f159c6b28ce8e", "bytes": 168}, {"path": "flow/04-klayout-checkpadmask/state_out.json", "sha256": "ddff122d561a33d6f041e1bfc755115e2dff393a2b742428764f159c6b28ce8e", "bytes": 168}, {"path": "flow/05-klayout-generateid/config.json", "sha256": "560c7b40e48d10dc014a7398aca51597bc9b4415461ba71a0c554fcb740b367b", "bytes": 11575}, {"path": "flow/05-klayout-generateid/klayout-generateid.log", "sha256": "79fd3dc1f0c441ee253d170b1ec798196baf6ac31c67d0f95b98ab80a6da2824", "bytes": 1835}, {"path": "flow/05-klayout-generateid/klayout-generateid.process_stats.json", "sha256": "a29f8b94238106f3e9af1c49589fc4e41965bddd68193ee33bb840a93bbdf84c", "bytes": 375}, {"path": "flow/05-klayout-generateid/runtime.txt", "sha256": "1d53686017673de7752084dbf307523b745985d323e79d575eab7acb165b3c69", "bytes": 12}, {"path": "flow/05-klayout-generateid/state_in.json", "sha256": "ddff122d561a33d6f041e1bfc755115e2dff393a2b742428764f159c6b28ce8e", "bytes": 168}, {"path": "flow/05-klayout-generateid/state_out.json", "sha256": "e5ab034d88cbf4f02c758aff84ad99bcd273e4528cf4edc92679bb4c5564f2d6", "bytes": 168}, {"path": "flow/06-klayout-render/config.json", "sha256": "ad97c7987649eab3dbd58c1127a8bddf392071d0452994398c06449d60fe64eb", "bytes": 12207}, {"path": "flow/06-klayout-render/klayout-render.log", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow/06-klayout-render/klayout-render.process_stats.json", "sha256": "5e8138839849cad45e5b7eea7e57c4a1df28278065ac5311733a634e31d413f5", "bytes": 367}, {"path": "flow/06-klayout-render/runtime.txt", "sha256": "813932387a620f63699b9c775e3b8e44b93bd34a4350781dfe32e7e60f89889a", "bytes": 12}, {"path": "flow/06-klayout-render/state_in.json", "sha256": "e5ab034d88cbf4f02c758aff84ad99bcd273e4528cf4edc92679bb4c5564f2d6", "bytes": 168}, {"path": "flow/06-klayout-render/state_out.json", "sha256": "69790c4bcd987a08323f85a4ded96298ecb0d32fe6a8120fd72d86d1d60aa74c", "bytes": 314}, {"path": "flow/07-klayout-density/config.json", "sha256": "f1d8a29201e6215c59e8dd03dd004d7ba8e2b4d9f7f658a73c1bcd92145777f4", "bytes": 12290}, {"path": "flow/07-klayout-density/klayout-density.log", "sha256": "ea31106f230207ba8e0d0b500275d908cf023b2cb90f78d59b29d27394388a56", "bytes": 11384}, {"path": "flow/07-klayout-density/klayout-density.process_stats.json", "sha256": "066dbebb073d688bbbd969bc8c11b72da45ef43fdf84354b2ccacb2c988b1e8f", "bytes": 369}, {"path": "flow/07-klayout-density/reports/density.klayout.json", "sha256": "985cc131e7b4867a77403682d07e0a7345570015cfe8f148b96a80c5d63912f4", "bytes": 35}, {"path": "flow/07-klayout-density/runtime.txt", "sha256": "21cc9f944671bf698c56ea911dab92f9fbda3b5f24ec6ed16bd810d0630f053e", "bytes": 12}, {"path": "flow/07-klayout-density/state_in.json", "sha256": "69790c4bcd987a08323f85a4ded96298ecb0d32fe6a8120fd72d86d1d60aa74c", "bytes": 314}, {"path": "flow/07-klayout-density/state_out.json", "sha256": "80d405c0bf826baa105b56ca73e85dcb9f3e8612c2436b0fb464444b10f839af", "bytes": 362}, {"path": "flow/07-klayout-density/xml_drc_report_to_json.log", "sha256": "3bcf612aebee78620e3adf6ce86d9bf59ea1b2cad857b6b43c50fe1262d405d0", "bytes": 45}, {"path": "flow/07-klayout-density/xml_drc_report_to_json.process_stats.json", "sha256": "182109616ee75cdd885a3d044c827188b93dd9f9ce504576a1cd2e2585871a83", "bytes": 371}, {"path": "flow/08-checker-klayoutdensity/config.json", "sha256": "551a98f6af485809a3a30db1f004485ed8dd53c39bca8caf028a7f3141b3f5a4", "bytes": 11550}, {"path": "flow/08-checker-klayoutdensity/runtime.txt", "sha256": "5dd108c20c1a7a6c4e3e775791ef6c39feb3e7d3e3b0bfea1d0d3b0ee8ff3cbe", "bytes": 12}, {"path": "flow/08-checker-klayoutdensity/state_in.json", "sha256": "80d405c0bf826baa105b56ca73e85dcb9f3e8612c2436b0fb464444b10f839af", "bytes": 362}, {"path": "flow/08-checker-klayoutdensity/state_out.json", "sha256": "80d405c0bf826baa105b56ca73e85dcb9f3e8612c2436b0fb464444b10f839af", "bytes": 362}, {"path": "flow/09-klayout-zeroareapolygons/config.json", "sha256": "f9f826482dd0660067853bf514e53230a94cf47bfe2f909049fa28b3567466a4", "bytes": 11969}, {"path": "flow/09-klayout-zeroareapolygons/klayout-zeroareapolygons.log", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow/09-klayout-zeroareapolygons/klayout-zeroareapolygons.process_stats.json", "sha256": "0d6785be3130762162043e0e394b92f093f93b8736385c88a4f2a9634e640ff6", "bytes": 371}, {"path": "flow/09-klayout-zeroareapolygons/reports/density.klayout.json", "sha256": "e5785bcc085ee8c69e5bec5639018ba844e387eb1b94de497ec40d66a2c00058", "bytes": 1087}, {"path": "flow/09-klayout-zeroareapolygons/runtime.txt", "sha256": "0d0cfe34b3880733187a750b7714571172be9ff2cdf4cca3a7080795c8602eb9", "bytes": 12}, {"path": "flow/09-klayout-zeroareapolygons/state_in.json", "sha256": "80d405c0bf826baa105b56ca73e85dcb9f3e8612c2436b0fb464444b10f839af", "bytes": 362}, {"path": "flow/09-klayout-zeroareapolygons/state_out.json", "sha256": "42ec8bebbb1958c80b31bda2923ad5583c05348d570d0fe1f42300907bc3157c", "bytes": 411}, {"path": "flow/09-klayout-zeroareapolygons/xml_drc_report_to_json.log", "sha256": "c053120105c6f8695d73d28e61f4c1686f5f4e77d76539794f37c740e982f319", "bytes": 50}, {"path": "flow/09-klayout-zeroareapolygons/xml_drc_report_to_json.process_stats.json", "sha256": "91a7e0da75982b81feda7e6245502bf8788c73e7540554b29af12680b4543da0", "bytes": 357}, {"path": "flow/10-checker-klayoutzeroareapolygons/config.json", "sha256": "78085aa3f5310f66e43a1a6a507511e2a31293357e12760c4f4071414c0555a9", "bytes": 11570}, {"path": "flow/10-checker-klayoutzeroareapolygons/runtime.txt", "sha256": "5dd108c20c1a7a6c4e3e775791ef6c39feb3e7d3e3b0bfea1d0d3b0ee8ff3cbe", "bytes": 12}, {"path": "flow/10-checker-klayoutzeroareapolygons/state_in.json", "sha256": "42ec8bebbb1958c80b31bda2923ad5583c05348d570d0fe1f42300907bc3157c", "bytes": 411}, {"path": "flow/10-checker-klayoutzeroareapolygons/state_out.json", "sha256": "42ec8bebbb1958c80b31bda2923ad5583c05348d570d0fe1f42300907bc3157c", "bytes": 411}, {"path": "flow/11-klayout-antenna/config.json", "sha256": "22a261fff820920f9211f96bcfd4538ee77892b22edfa5071a9c555725589f59", "bytes": 12253}, {"path": "flow/11-klayout-antenna/klayout-antenna.log", "sha256": "ba78f765f1a928fd558efea736d3085654ac13608aa68f1e67c3a16a87715065", "bytes": 14214}, {"path": "flow/11-klayout-antenna/klayout-antenna.process_stats.json", "sha256": "250ec8dbf9d7ff782930be75688ad8cfe70c71ea54ad23872125a854f24bd82a", "bytes": 369}, {"path": "flow/11-klayout-antenna/reports/antenna.klayout.json", "sha256": "5156c1f39453297d8adcc426452f701e40e506c505782d41e6ff98895fda04e2", "bytes": 659}, {"path": "flow/11-klayout-antenna/runtime.txt", "sha256": "8f306194677f566f2501b04b1b99e059e67f68debd8dfa0b03115e405b3b9a3b", "bytes": 12}, {"path": "flow/11-klayout-antenna/state_in.json", "sha256": "42ec8bebbb1958c80b31bda2923ad5583c05348d570d0fe1f42300907bc3157c", "bytes": 411}, {"path": "flow/11-klayout-antenna/state_out.json", "sha256": "2012364c9e8563bdb396514bed123bf3ea57d1ad4f58b797d2c1a85d3ac3df9a", "bytes": 455}, {"path": "flow/11-klayout-antenna/xml_drc_report_to_json.log", "sha256": "26254726d4a247299fe7d8676612dc18541e96e27fed4de27f9c8eee8bc059cb", "bytes": 45}, {"path": "flow/11-klayout-antenna/xml_drc_report_to_json.process_stats.json", "sha256": "5936e231dfdf62531a6449e3adae285eff51302aceb386c06514159eee87c4ad", "bytes": 372}, {"path": "flow/12-checker-klayoutantenna/config.json", "sha256": "37eee3ee5e6caad8e525bff580a0889a6da0a8a1fa085eb4c69fcb3409183d54", "bytes": 11550}, {"path": "flow/12-checker-klayoutantenna/runtime.txt", "sha256": "5dd108c20c1a7a6c4e3e775791ef6c39feb3e7d3e3b0bfea1d0d3b0ee8ff3cbe", "bytes": 12}, {"path": "flow/12-checker-klayoutantenna/state_in.json", "sha256": "2012364c9e8563bdb396514bed123bf3ea57d1ad4f58b797d2c1a85d3ac3df9a", "bytes": 455}, {"path": "flow/12-checker-klayoutantenna/state_out.json", "sha256": "2012364c9e8563bdb396514bed123bf3ea57d1ad4f58b797d2c1a85d3ac3df9a", "bytes": 455}, {"path": "flow/13-magic-drc/config.json", "sha256": "06f77f91e0e08095584bba6fe1e15a439894d1405f85ce7c371a88f0c56fbf09", "bytes": 54582}, {"path": "flow/13-magic-drc/magic-drc.log", "sha256": "7ba063340db430df61013b8c4b9649fc2ddf0492cf4ddf43a99b6348c74672c9", "bytes": 128891}, {"path": "flow/13-magic-drc/magic-drc.process_stats.json", "sha256": "22a13abf771c3139a84f763f6fea1160549a712da0dfaff2eeb500897358d216", "bytes": 367}, {"path": "flow/13-magic-drc/reports/drc.magic.rpt", "sha256": "62913411eff229e7d8ebb93848e518efe8a14975beb31ba0a19386d17a8fbff0", "bytes": 102}, {"path": "flow/13-magic-drc/runtime.txt", "sha256": "e4480e262be56f31902d6b050ba3a363c912678e28b51698b46d4498de2b5173", "bytes": 12}, {"path": "flow/13-magic-drc/state_in.json", "sha256": "2012364c9e8563bdb396514bed123bf3ea57d1ad4f58b797d2c1a85d3ac3df9a", "bytes": 455}, {"path": "flow/13-magic-drc/state_out.json", "sha256": "1f23e8a839f879a8313ccf29a4634178443bfd371b7ffd34b1bbcf1e70e08d6f", "bytes": 493}, {"path": "flow/14-checker-magicdrc/config.json", "sha256": "3ac0ed71a6415c46a67b87604d28c7794b43bd0dc63796eab7924a284d2dafdb", "bytes": 11539}, {"path": "flow/14-checker-magicdrc/runtime.txt", "sha256": "5dd108c20c1a7a6c4e3e775791ef6c39feb3e7d3e3b0bfea1d0d3b0ee8ff3cbe", "bytes": 12}, {"path": "flow/14-checker-magicdrc/state_in.json", "sha256": "1f23e8a839f879a8313ccf29a4634178443bfd371b7ffd34b1bbcf1e70e08d6f", "bytes": 493}, {"path": "flow/14-checker-magicdrc/state_out.json", "sha256": "1f23e8a839f879a8313ccf29a4634178443bfd371b7ffd34b1bbcf1e70e08d6f", "bytes": 493}, {"path": "flow/15-klayout-drc/config.json", "sha256": "c1a2dcb004ec255875e5ba9cc173446da11466ea2b7e121f0efe23c99cea6ab0", "bytes": 12290}, {"path": "flow/15-klayout-drc/klayout-drc.log", "sha256": "bbf0e3c3b68f3b75a47823dc4d5c758ae149f6b532c6132b2eefa2dfe9f84d60", "bytes": 97316}, {"path": "flow/15-klayout-drc/klayout-drc.process_stats.json", "sha256": "9e0e4d51b4a31ed70584071377560224b0367a25228dd2aa8f2ee0f3eef253f7", "bytes": 368}, {"path": "flow/15-klayout-drc/reports/drc.klayout.json", "sha256": "f62a5dd843f93a0797024327044456297034ac354a44a16a7371bea1d834ffd9", "bytes": 14310}, {"path": "flow/15-klayout-drc/runtime.txt", "sha256": "a99b7c8db2cf7ff8c84d8fba8e1c6e74efbfc86808aa968bf6ad07aa1ae96436", "bytes": 12}, {"path": "flow/15-klayout-drc/state_in.json", "sha256": "1f23e8a839f879a8313ccf29a4634178443bfd371b7ffd34b1bbcf1e70e08d6f", "bytes": 493}, {"path": "flow/15-klayout-drc/state_out.json", "sha256": "cec0bc0900f3ac27fc3225d1aaf7a0cfd4aca1db1400c3ffac05afb62df2b01f", "bytes": 533}, {"path": "flow/15-klayout-drc/xml_drc_report_to_json.log", "sha256": "d145c58244c876c4aca168707ecf2096ffe222eb25210e8ed44702961da6082a", "bytes": 41}, {"path": "flow/15-klayout-drc/xml_drc_report_to_json.process_stats.json", "sha256": "6fe38738874e7b8361e47c2a7b1055ca725e352d844be405944de2e616fd3d80", "bytes": 371}, {"path": "flow/16-checker-klayoutdrc/config.json", "sha256": "db7aa692fd263b58293794feebbe3a8d2cb944ba37c2d4ec9db3d7ac7df96917", "bytes": 11542}, {"path": "flow/16-checker-klayoutdrc/runtime.txt", "sha256": "5dd108c20c1a7a6c4e3e775791ef6c39feb3e7d3e3b0bfea1d0d3b0ee8ff3cbe", "bytes": 12}, {"path": "flow/16-checker-klayoutdrc/state_in.json", "sha256": "cec0bc0900f3ac27fc3225d1aaf7a0cfd4aca1db1400c3ffac05afb62df2b01f", "bytes": 533}, {"path": "flow/16-checker-klayoutdrc/state_out.json", "sha256": "cec0bc0900f3ac27fc3225d1aaf7a0cfd4aca1db1400c3ffac05afb62df2b01f", "bytes": 533}, {"path": "flow/17-klayout-writelayout/config.json", "sha256": "c55940d127decebeabc6b59a165fc070fa92c0c4efe1b79ca97c8c4da6aa00f5", "bytes": 11543}, {"path": "flow/17-klayout-writelayout/runtime.txt", "sha256": "5dd108c20c1a7a6c4e3e775791ef6c39feb3e7d3e3b0bfea1d0d3b0ee8ff3cbe", "bytes": 12}, {"path": "flow/17-klayout-writelayout/state_in.json", "sha256": "cec0bc0900f3ac27fc3225d1aaf7a0cfd4aca1db1400c3ffac05afb62df2b01f", "bytes": 533}, {"path": "flow/17-klayout-writelayout/state_out.json", "sha256": "cec0bc0900f3ac27fc3225d1aaf7a0cfd4aca1db1400c3ffac05afb62df2b01f", "bytes": 533}, {"path": "flow/error.log", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow/final/metrics.json", "sha256": "6c3a79b2fcd586e74d2ec512994da1d45bf4b676331a2c46a96dbd2ad8c3fbab", "bytes": 197}, {"path": "flow/flow.log", "sha256": "f29fc74fc5284090749176e0863cc2afd85e52a97e59dbfe6dddcc4721afc045", "bytes": 4910}, {"path": "flow/resolved.json", "sha256": "b1169077b801d60ab481169efff8befd781616b46c516e9c076c4f10718c67ce", "bytes": 56708}, {"path": "flow/warning.log", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow-files.txt", "sha256": "9a6a5bfd88bf72ec757dc1989bbeaeb8630827ede04faedc70e324623a32cc7b", "bytes": 5912}, {"path": "harness.log", "sha256": "d7c85aeef4c718400473e8bd39aac93a6da704fedeca3b289f3f29af15c50d3d", "bytes": 2444}, {"path": "phases.txt", "sha256": "5db03acedcbb2b6cafbb2d85a72995f458a828aea1b494f35b137146e9581a26", "bytes": 403}, {"path": "precheck.json", "sha256": "09ff1d117200b59a39b7b7b272484ab7d4f0ac842bed256fd11b37bc3c1b1284", "bytes": 4288}, {"path": "run.json", "sha256": "db9836fdf3c1bafdf5d6e052349ad35ef93db881c31ae6b418b6089365ffd840", "bytes": 620}, {"path": "status.json", "sha256": "8bb7d0d9f716038251a9a2dd2a5b9522e2115581623f5418a33f339410c02234", "bytes": 533}, {"path": "tools.json", "sha256": "c8862097bbfdec6f7dee747c72a0a03a5e4032ea48ee441fb4bb10db258bed59", "bytes": 703}]

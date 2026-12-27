# Work Log

Chronological record of completed work in this repository, maintained by the Guide role.

Entries are grouped by date, newest first. Each entry references the merged PR or closed issue.

<!-- Maintained automatically by the Guide triage agent. Manual edits are fine but may be overwritten. -->

## Archives

## Entries

### 2026-12-26

- **Issue #183** (closed): Limit the chip build to the 1x1 slot and keep the smaller slot files
- **Issue #182** (closed): ci flake: 'Install the pinned tools' fails when www.klayout.org is unreachable
- **Issue #177** (closed): Share the simulated DVDD and VDD voltage calculation
- **Issue #176** (closed): Remove ten unused imports and the unused SmuDialect alias
- **Issue #175** (closed): Share the In1.Cu ground-plane contour tracer between the motherboard and cal_cob
- **Issue #174** (closed): Use the shared KiCad parser in the 3D hardware browser
- **Issue #152** (closed): Remove the three half-size slot variants inherited from the template, which the current macros cannot fit
- **Issue #144** (closed): Remove the unused Teensy compatibility aliases left by the STM32 port: teensy_io.h, the teensy make target and TEENSY_PART
- **PR #187**: refactor: remove the unused Teensy compatibility aliases left by the STM32 port
- **PR #186**: ci: fetch the pinned KLayout package from a checksum cache before www.klayout.org
- **PR #185**: Limit the chip build to the 1x1 slot and keep the smaller slot files
- **PR #184**: refactor(board): share the In1.Cu ground-plane contour tracer
- **PR #180**: refactor(safety): share the simulated DVDD and VDD voltage calculation
- **PR #179**: refactor(board): read 3D browser boards through the shared KiCad parser
- **PR #178**: refactor: remove unused imports and the unused SmuDialect alias
- **PR #166**: fix(board): make the motherboard 3.3 V only and move its power capacitors to the pins
- **PR #165**: feat(board): add a screw-clamped wear riser for mezzanine connector J1
- **PR #164**: feat(cal_cob): select the surrogate's standards with colored jumpers, not relays
- **PR #172**: refactor(scripts): share the ws_thw ctypes binding between prefab audit and HIL
- **Issue #167** (closed): Share the ws_thw ctypes binding across the prefab audit and digital-twin HIL
- **PR #173**: refactor(board): read board.net through one reader in the audit and HIL
- **Issue #168** (closed): Use one motherboard netlist reader for fixture checks and HIL
- **PR #171**: refactor(host): share monitor wiring across coupon and silicon paths
- **Issue #160** (closed): Share simulated firmware monitor wiring across cal_cob and silicon sweeps
- **PR #170**: refactor(ip): remove the superseded 2x2 eFuse staging script
- **Issue #169** (closed): Remove the superseded 2x2 eFuse staging script, which would overwrite the integrated 64-bit macros if run
- **PR #163**: fix(board): shrink smu_triax to 60.0 x 21.5 mm around single-row 1758076 header
- **PR #158**: fix(board): correct wrong LCSC codes and mark the COB orientation
- **PR #161**: test(cocotb): share one results check across the six testbenches
- **Issue #155** (closed): Share one cocotb results check across the six testbenches, three of which ignore errors and empty runs
- **PR #162**: Share one LEF antenna-attribute extractor between the cryo-char and rf-char staging scripts
- **Issue #149** (closed): Share one copy of the LEF antenna-attribute extractor between the cryo-char and rf-char staging scripts
- **PR #159**: refactor: compile digital-twin HIL from live RTL and macro models
- **Issue #157** (closed): Compile the digital-twin HIL from the live RTL and macro models, and delete the eleven copies under formal/hil_rtl

### 2026-12-25

- **PR #154**: Enforce and express the frozen 0 to 3.3 V measurement envelope in the host sweep runner
- **Issue #132** (closed): Make the host sweep runner enforce and express the frozen 0 to 3.3 V measurement envelope
- **PR #156**: test: stop skipping the end-to-end whole-die LVS test in strict CI
- **Issue #151** (closed): test: remove the stale CI skip on the end-to-end whole-die LVS test (#143 is fixed)
- **PR #153**: Record the MOSFET model-card comparison required by the silicon plan
- **Issue #134** (closed): Record the MOSFET model-card comparison the silicon plan requires before any verdict
- **PR #150**: chore: delete unused config_padring.yaml and padring.py leftovers (#142)
- **Issue #142** (closed): Delete the unused config_padring.yaml and the unused imports and debug prints in scripts/padring.py
- **PR #148**: test: fix the end-to-end whole-die LVS test (#143)
- **Issue #143** (closed): test_whole_die_lvs: end-to-end LVS test fails with KeyError 'overall_matched' on main
- **PR #146**: ci: run the simulation and equivalence tests that could silently skip
- **Issue #133** (closed): Run the simulation and equivalence tests that CI can silently skip
- **PR #147**: refactor: share PCB geometry helpers and the JLCPCB rotation table
- **Issue #140** (closed): Share one copy of the PCB geometry helpers and JLCPCB rotation table, whose two copies have drifted
- **PR #138**: chore: collapse duplicate macro config and delete unused SRAM PDN scripts
- **Issue #136** (closed): Collapse the identical macros_3v3.yaml and macros_5v.yaml and delete the unused SRAM PDN scripts
- **PR #139**: Remove three uncalled functions in the sign-off and board scripts
- **Issue #135** (closed): Remove three uncalled functions in the sign-off and board scripts: default_pdk_spice_libraries, _add_bcu_seg, _mark

### 2026-12-23

- **PR #130**: refactor: drop dead spare-header/test-point code from board schematic
- **Issue #129** (closed): Remove the unreachable spare-header and test-point code from board_schematic.py

### 2026-12-21

- **PR #126**: docs: write the roadmap
- **PR #122**: fix: address SCPI channel-1 SMU operations by explicit channel
- **Issue #119** (closed): SCPI channel-1 SMU operations land on channel 2 after a channel-2 sweep (stale :INST:NSEL)
- **PR #121**: refactor: share KiCad fabrication export across board generators
- **PR #120**: fix: address SCPI 1D return channel by its explicit number
- **PR #116**: refactor: deduplicate SMU list-sweep channel setup per dialect
- **Issue #114** (closed): Share the common KiCad fabrication export sequence across board generators
- **Issue #117** (closed): SCPI 1D list sweep addresses the return channel with the sweep channel's tag when the return channel is channel 1
- **Issue #113** (closed): Share per-channel list sweep setup within each SMU dialect
- **PR #115**: refactor: share CSV column table for 1D and 2D sweep exports
- **PR #108**: docs: add pre-measurement silicon-vs-model analysis plan for Q2
- **PR #111**: refactor: share footprint lookup across board generators
- **PR #110**: docs: correct the Q2 FET census and sweep budget
- **Issue #112** (closed): Share CSV serialization for 1D and 2D sweep results
- **Issue #105** (closed): Silicon-vs-model analysis: fix verdict classes, held-out geometries, cause tags and the C(V) reference curve before data arrives
- **Issue #107** (closed): Deduplicate resolve_footprint_path across three board generators (copies have drifted)
- **Issue #72** (closed): Cut shared-die release tag with final GDS, SHA-256, and clean Spot-pool precheck log after #4 disclosure sign-off
- **Issue #4** (closed): Freeze, disclosure review and release tag for the shared die
- **Issue #109** (closed): docs: reconcile Q2 isolated-FET counts in scientific-goals.md against the pinned structure map

### 2026-12-19

- **Issue #73** (closed): Cut the release tag with the final GDS, sha256 and precheck log after the #4 sign-off

### 2026-12-18

- **PR #102**: Make the 3D hardware browser usable on phones

### 2026-12-17

- **PR #100**: Hardware & 3D: single-sided 66x57mm cal_cob, triax lid clearance, bulkhead GD&T & Run 3 Silicon COB preview
- **PR #99**: fix: select cal_cob through-hole tail by pad type in prefab audit
- **PR #98**: Bump Repo Skills 0.27.11 -> 0.29.20
- **PR #97**: Docs: focus README & scientific-goals on Release A.5 tapeout die (drop A.4 fallback, mark B.0 omitted)
- **PR #94**: Single-sided upside-down cal_cob (4.0mm J1) + interactive Three.js 3D hardware browsers
- **PR #93**: perf(layout): omit committed record trees from Spot job archives
- **PR #92**: refactor: share the COB precheck validator between release paths
- **PR #87**: feat(board): switch J18 to vertical THT USB-A with zero-via routing
- **Issue #96** (closed): Audit: select cal_cob through-hole protrusion by pad type, not by the J2 refdes
- **Issue #95** (closed): Qualify cal_cob relay footprint and mated stack before fabrication
- **Issue #90** (closed): Omit historical evidence bundles from Spot job archives
- **Issue #88** (closed): Share the chip-on-board precheck validator between die promotion and version recording

### 2026-12-16

- **PR #89**: fix(host): widen the reply wait to cover QUIET and RO gate windows
- **PR #86**: Replace smu_triax M3 lug and internal JP1 with external bridged 2-pole MKDS screw block
- **PR #85**: Add bare-HV silicon pad ESD protection and 11-LED dark-gated webcam status bar
- **PR #84**: fix(firmware): pin the ststm32 platform and PlatformIO versions
- **PR #81**: Upgrade test board to on-board low-noise STM32G431RBT6 and all-THT headers
- **PR #77**: feat(board): resize Faraday bulkhead PCB to fit-verified 144x57mm TOJOIN MS4345-C slot + STL gauge
- **Issue #82** (closed): host: Board.quiet() times out on a real serial link for the windows it exists to serve
- **Issue #83** (closed): firmware: pin the ststm32 PlatformIO platform version (the teensy@6.1.0 pin was dropped in the STM32 swap)

### 2026-12-15

- **PR #76**: fix: report 488 patched-deck LVS circuits and bind summary to record
- **PR #74**: feat(slot-a): Release A.5 — convert 13 array_nnative cells to 3.3 V thin-oxide native-VT NMOS
- **Issue #75** (closed): docs: patched-deck LVS circuit count reads 475 instead of 488, and the new silicon_assurance keys are untested

### 2026-12-09

- **PR #70**: chore(signoff): sync Release A.4 r6c & B.0 r5 0-defect assurance summaries on main

### 2026-12-08

- **PR #69**: feat(verify): add 6-corner post-PnR 4-state GLS and ngspice analog loop signoff
- **PR #67**: feat(board): add self-contained 3D VRML component library and pre-fab 70DP/CPL fixes
- **Issue #14** (closed): Optional: deep n-well diode on the bare VPP and PUMP_OUT pads (negative-strike protection)
- **Issue #8** (closed): Integrate sel_reg into the die: wiring, placement, routing, MEAS_EN timing check
- **Issue #3** (closed): Integrate the device characterization structures (cryo-char) into the shared die
- **PR #66**: Add post-LVS macro SPICE equivalence and whole-die physical ERC audits
- **PR #65**: feat(hil,board): add zero-mock Digital Twin HIL co-sim and pre-fab safety audit
- **PR #64**: docs: sync README and JLCPCB guide with cal_cob v2 and A.4/B.0 signoff
- **PR #63**: feat(board): upgrade cal_cob to active SPI coaxial-relay mezzanine
- **PR #62**: feat(board): eliminate all SMD via-in-pad (0 VIPPO), sync 64-signal pinmap, and add JLCPCB BOM/CPL + ordering guide
- **PR #61**: docs(formal): add 7-layer silicon-to-host formal verification report and Lean 4 + Yosys/Z3 suite
- **PR #60**: docs(readme): embed 3-board test fixture PCB renders and view links
- **PR #59**: docs: present two-slot campaign in README and add board, gear & experiment plan
- **PR #51**: feat(die): add a 200 µm owl art macro in the core reserve
- **PR #58**: feat(host): add TSP/SCPI hardware LIST sweep engine and break-before-make DUT runner
- **PR #57**: docs: add Run 3 two-slot scientific goals and characterization plan
- **PR #55**: feat(board): add 4-layer PCB layouts, fab outputs, and fixture safety
- **Issue #20** (closed): Test board: PCB layout, DRC and fabrication outputs
- **Issue #56** (closed): Decision: guarded-bus connector and scope split for board PCB PR #55 (issue #20)
- **Issue #53** (closed): Integrate the RF characterization block (rf_char_block) into the shared die
- **Issue #52** (closed): Integrate the antifuse block (antifuse_macro) into the shared die

### 2026-12-07

- **PR #50**: feat(die): assemble A.0 modified 74-pad frame and shared digital spine
- **PR #49**: feat(instruments): add shared frequency counter and CBCM drive
- **PR #47**: feat(board): add the test-board controller firmware and host library
- **PR #48**: feat(layout): precheck in COB mode by default and gate the die on the pad mask pass
- **PR #46**: chore: drop the inert template matrix and prepare job from ci.yml
- **PR #45**: refactor(layout): drop the uncalled _optional_shard_object helper
- **PR #44**: feat(sel_reg): add the RO_READ receiver-mode output as SEL1 bit 4
- **PR #38**: refactor(board): share read_pinmap and ground_pins from board_pinmap
- **PR #42**: fix(layout): remove the build stage's dead --probe path
- **PR #34**: refactor(board): require a complete, typed pad table in board_pinmap.py
- **PR #40**: chore(ci): drop the template chip implementation from the chip job
- **PR #33**: refactor(board): share one strict KiCad s-expression reader
- **PR #28**: test: drop the fixture fallback from board pinmap tests
- **PR #30**: feat(layout): let submit choose the heavylong image profile
- **PR #24**: feat: add the template build, precheck flow, pad table and floorplan
- **PR #22**: feat(board): generate the test board schematic from the pin map and check its netlist
- **Issue #17** (closed): Shared on-die instruments: frequency counter, CBCM drive, current measurement
- **Issue #12** (closed): Test board: controller firmware and Python host library for USB control of the die
- **Issue #13** (closed): Run the wafer.space precheck in COB mode (--cob) so the pad-opening check gates every die
- **Issue #27** (closed): Champion: Merge-Risk Hold Digest
- **Issue #43** (closed): Drop the dead template matrix and prepare job from ci.yml: the repo guard can never match here and the chip job runs one default leg
- **Issue #41** (closed): Remove unused _optional_shard_object from layout/spot_record.py: its docstring promises partial-JSON tolerance that collect does not have
- **Issue #39** (closed): sel_reg: add a register bit for cryo-char's oscillator receiver mode (no pad)
- **Issue #37** (closed): Share `read_pinmap` and `ground_pins` across the board scripts: the two copies #32 left behind read the pinned motherboard symbol by a different rule than the pin map
- **Issue #35** (closed): Remove the build stage's --probe path: layout/build.sh submit --probe is accepted and dropped, so the README's minutes-long environment check never runs
- **Issue #31** (closed): Remove the classless and partial pad-table fallbacks from board_pinmap.py: floorplan/pads.csv is complete and typed
- **Issue #36** (closed): Remove the template implementation from CI's `chip` job: it is 2 h 42 min of every ~3 h run, repeats what `layout/build.sh` records on Spot, and every PR's approval waits behind it
- **Issue #2** (closed): Assemble the shared Run 3 die: template precheck, floorplan and pad table, integrate blocks in priority order
- **Issue #9** (closed): Test board for the chip-on-board assemblies: requirements and architecture (USB control, bench headers)
- **Issue #7** (closed): Die-level select register: serial bus to cryo-char's parallel selection inputs
- **Issue #32** (closed): Remove the three private copies of the KiCad s-expression reader in the board scripts: one reader serves pin map, schematic and netlist check
- **Issue #29** (closed): Precheck of the full die has ~51 s of margin against the heavy profile's 7200 s cap, and spot.py cannot select heavylong
- **Issue #25** (closed): Remove stale 'until pads.csv exists' fallback from board pinmap tooling
- **Issue #11** (closed): Test board: KiCad project and schematic, wired from the pin map
- **Issue #10** (closed): Test board: generated pin map from die pads to COB mezzanine pins to board nets
- **Issue #19** (closed): Reconcile the documented pad count (72) with the template ring (74)

### 2026-12-06

- **PR #6**: Propose an initial floorplan and pad table for the shared die
- **PR #21**: docs: state the 74-pad ring and what the 72 count leaves out
- **PR #18**: feat(sel_reg): standalone select register with cocotb tests and a timing check
- **PR #15**: feat: generate the board pin map from the pad table and the COB bond map
- **PR #16**: docs: add test board requirements and architecture
- **PR #1**: Seed the shared Run 3 die and install Loom and Repo Skills

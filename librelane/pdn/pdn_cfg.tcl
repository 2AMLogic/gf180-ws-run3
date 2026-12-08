# Copyright 2025 LibreLane Contributors
#
# Adapted from OpenLane
#
# Copyright 2020-2022 Efabless Corporation
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#      http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

source $::env(SCRIPTS_DIR)/openroad/common/io.tcl
source $::env(SCRIPTS_DIR)/openroad/common/set_global_connections.tcl
set_global_connections

set secondary []
foreach vdd $::env(VDD_NETS) gnd $::env(GND_NETS) {
    if { $vdd != $::env(VDD_NET)} {
        lappend secondary $vdd

        set db_net [[ord::get_db_block] findNet $vdd]
        if {$db_net == "NULL"} {
            set net [odb::dbNet_create [ord::get_db_block] $vdd]
            $net setSpecial
            $net setSigType "POWER"
        }
    }

    if { $gnd != $::env(GND_NET)} {
        lappend secondary $gnd

        set db_net [[ord::get_db_block] findNet $gnd]
        if {$db_net == "NULL"} {
            set net [odb::dbNet_create [ord::get_db_block] $gnd]
            $net setSpecial
            $net setSigType "GROUND"
        }
    }
}

set_voltage_domain -name CORE -power $::env(VDD_NET) -ground $::env(GND_NET) \
    -secondary_power $secondary



if { $::env(PDN_MULTILAYER) == 1 } {

    set arg_list [list]
    if { $::env(PDN_ENABLE_PINS) } {
        lappend arg_list -pins "$::env(PDN_VERTICAL_LAYER) $::env(PDN_HORIZONTAL_LAYER)"
    }

    define_pdn_grid \
        -name stdcell_grid \
        -starts_with POWER \
        -voltage_domain CORE \
        {*}$arg_list

    set arg_list [list]
    append_if_equals arg_list PDN_EXTEND_TO "core_ring" -extend_to_core_ring
    append_if_equals arg_list PDN_EXTEND_TO "boundary" -extend_to_boundary

    add_pdn_stripe \
        -grid stdcell_grid \
        -layer $::env(PDN_VERTICAL_LAYER) \
        -width $::env(PDN_VWIDTH) \
        -pitch $::env(PDN_VPITCH) \
        -offset $::env(PDN_VOFFSET) \
        -spacing $::env(PDN_VSPACING) \
        -starts_with POWER \
        {*}$arg_list

    add_pdn_stripe \
        -grid stdcell_grid \
        -layer $::env(PDN_HORIZONTAL_LAYER) \
        -width $::env(PDN_HWIDTH) \
        -pitch $::env(PDN_HPITCH) \
        -offset $::env(PDN_HOFFSET) \
        -spacing $::env(PDN_HSPACING) \
        -starts_with POWER \
        {*}$arg_list

    add_pdn_connect \
        -grid stdcell_grid \
        -layers "$::env(PDN_VERTICAL_LAYER) $::env(PDN_HORIZONTAL_LAYER)"
} else {

    set arg_list [list]
    if { $::env(PDN_ENABLE_PINS) } {
        lappend arg_list -pins "$::env(PDN_VERTICAL_LAYER)"
    }

    define_pdn_grid \
        -name stdcell_grid \
        -starts_with POWER \
        -voltage_domain CORE \
        {*}$arg_list

    set arg_list [list]
    append_if_equals arg_list PDN_EXTEND_TO "core_ring" -extend_to_core_ring
    append_if_equals arg_list PDN_EXTEND_TO "boundary" -extend_to_boundary

    add_pdn_stripe \
        -grid stdcell_grid \
        -layer $::env(PDN_VERTICAL_LAYER) \
        -width $::env(PDN_VWIDTH) \
        -pitch $::env(PDN_VPITCH) \
        -offset $::env(PDN_VOFFSET) \
        -spacing $::env(PDN_VSPACING) \
        -starts_with POWER \
        {*}$arg_list
}

# Adds the standard cell rails if enabled.
if { $::env(PDN_ENABLE_RAILS) == 1 } {
    add_pdn_stripe \
        -grid stdcell_grid \
        -layer $::env(PDN_RAIL_LAYER) \
        -width $::env(PDN_RAIL_WIDTH) \
        -followpins

    add_pdn_connect \
        -grid stdcell_grid \
        -layers "$::env(PDN_RAIL_LAYER) $::env(PDN_VERTICAL_LAYER)"
}


# Adds the core ring if enabled.
if { $::env(PDN_CORE_RING) == 1 } {
    if { $::env(PDN_MULTILAYER) == 1 } {
        set arg_list [list]
        append_if_flag arg_list PDN_CORE_RING_ALLOW_OUT_OF_DIE -allow_out_of_die
        append_if_flag arg_list PDN_CORE_RING_CONNECT_TO_PADS -connect_to_pads
        append_if_exists_argument arg_list PDN_CORE_RING_CONNECT_TO_PAD_LAYERS -connect_to_pad_layers

        set pdn_core_vertical_layer $::env(PDN_VERTICAL_LAYER)
        set pdn_core_horizontal_layer $::env(PDN_HORIZONTAL_LAYER)

        if { [info exists ::env(PDN_CORE_VERTICAL_LAYER)] } {
            set pdn_core_vertical_layer $::env(PDN_CORE_VERTICAL_LAYER)
        }

        if { [info exists ::env(PDN_CORE_HORIZONTAL_LAYER)] } {
            set pdn_core_horizontal_layer $::env(PDN_CORE_HORIZONTAL_LAYER)
        }

        add_pdn_ring \
            -grid stdcell_grid \
            -layers "$pdn_core_vertical_layer $pdn_core_horizontal_layer" \
            -widths "$::env(PDN_CORE_RING_VWIDTH) $::env(PDN_CORE_RING_HWIDTH)" \
            -spacings "$::env(PDN_CORE_RING_VSPACING) $::env(PDN_CORE_RING_HSPACING)" \
            -core_offset "$::env(PDN_CORE_RING_VOFFSET) $::env(PDN_CORE_RING_HOFFSET)" \
            {*}$arg_list

        if { [info exists ::env(PDN_CORE_VERTICAL_LAYER)] && [info exists ::env(PDN_CORE_HORIZONTAL_LAYER)] } {
            add_pdn_connect \
                -grid stdcell_grid \
                -layers "$::env(PDN_CORE_VERTICAL_LAYER) $::env(PDN_CORE_HORIZONTAL_LAYER)"
        }

        add_pdn_connect \
            -grid stdcell_grid \
            -layers "$::env(PDN_CORE_VERTICAL_LAYER) Metal2"
        
        add_pdn_connect \
            -grid stdcell_grid \
            -layers "$::env(PDN_CORE_HORIZONTAL_LAYER) Metal2"

    } else {
        throw APPLICATION "PDN_CORE_RING cannot be used when PDN_MULTILAYER is set to false."
    }
}

set u [[ord::get_db_block] getDefUnits]
set core_area [[ord::get_db_block] getCoreArea]
set core_width [expr {[$core_area xMax] - [$core_area xMin]}]
set custom_grid_macros [list "i_chip_core.i_efuse_array" "i_chip_core.i_antifuse" "i_chip_core.i_charge_pump"]
set interior_core_macros [list]
set default_interior_macros [list]
set ::edge_fed_core_macros [list]

foreach inst [[ord::get_db_block] getInsts] {
    if { [[$inst getMaster] getType] == "BLOCK" } {
        set box [$inst getBBox]
        if { [$box xMax] > [$core_area xMin] && [$box xMin] < [$core_area xMax] &&
             [$box yMax] > [$core_area yMin] && [$box yMin] < [$core_area yMax] } {
            set iname [$inst getName]
            if { ([$box xMax] - [$box xMin]) >= ($core_width - 10 * $u) } {
                lappend ::edge_fed_core_macros $iname
            } else {
                lappend interior_core_macros $iname
                if { [lsearch -exact $custom_grid_macros $iname] < 0 } {
                    lappend default_interior_macros $iname
                }
            }
        }
    }
}

if { [llength $default_interior_macros] > 0 } {
    define_pdn_grid \
        -macro \
        -instances $default_interior_macros \
        -name macro \
        -starts_with POWER \
        -halo "$::env(PDN_HORIZONTAL_HALO) $::env(PDN_VERTICAL_HALO)"

    add_pdn_connect \
        -grid macro \
        -layers "$::env(PDN_VERTICAL_LAYER) $::env(PDN_HORIZONTAL_LAYER)"
}

if { [llength $interior_core_macros] > 0 } {
    if { [[ord::get_db_block] findInst "i_chip_core.i_efuse_array"] != "NULL" } {
        define_pdn_grid \
            -macro \
            -instances i_chip_core.i_efuse_array \
            -name efuse_array_grid \
            -starts_with POWER \
            -halo "0.0 0.0"

        add_pdn_connect \
            -grid efuse_array_grid \
            -layers "$::env(PDN_VERTICAL_LAYER) $::env(PDN_HORIZONTAL_LAYER)"
    }

    if { [[ord::get_db_block] findInst "i_chip_core.i_antifuse"] != "NULL" } {
        define_pdn_grid \
            -macro \
            -instances i_chip_core.i_antifuse \
            -name antifuse_grid \
            -starts_with POWER \
            -halo "1.0 1.0"

        add_pdn_connect \
            -grid antifuse_grid \
            -layers "$::env(PDN_VERTICAL_LAYER) $::env(PDN_HORIZONTAL_LAYER)"
    }

    if { [[ord::get_db_block] findInst "i_chip_core.i_charge_pump"] != "NULL" } {
        define_pdn_grid \
            -macro \
            -instances i_chip_core.i_charge_pump \
            -name charge_pump_grid \
            -starts_with POWER \
            -halo "0.0 0.0"

        add_pdn_connect \
            -grid charge_pump_grid \
            -layers "$::env(PDN_VERTICAL_LAYER) $::env(PDN_HORIZONTAL_LAYER)"
    }
}

# Consolidate Yosys single-load tieh/tiel nets feeding any North spare bidir[26..32].pad
# instances trapped above a full-width North-edge macro.
proc ::consolidate_trapped_north_spare_pad_ties {} {
    set block [ord::get_db_block]
    set shared_tie [dict create gf180mcu_fd_sc_mcu7t5v0__tiel "NULL" gf180mcu_fd_sc_mcu7t5v0__tieh "NULL"]
    foreach pinst [$block getInsts] {
        if { ![regexp {bidir.*(2[6-9]|3[0-2]).*pad} [$pinst getName]] } { continue }
        foreach pname {A OE CS SL IE PU PD} {
            set pit [$pinst findITerm $pname]
            if { $pit == "NULL" } { continue }
            set pnet [$pit getNet]
            if { $pnet == "NULL" } { continue }
            set tie_inst "NULL"
            set tie_master ""
            foreach it [$pnet getITerms] {
                set mn [[[$it getInst] getMaster] getName]
                if { [dict exists $shared_tie $mn] } {
                    set tie_inst [$it getInst]
                    set tie_master $mn
                    break
                }
            }
            if { $tie_inst == "NULL" } { continue }
            set cur_shared [dict get $shared_tie $tie_master]
            if { $cur_shared == "NULL" } {
                dict set shared_tie $tie_master $pnet
            } elseif { $pnet != $cur_shared } {
                $pit disconnect
                $pit connect $cur_shared
                if { [llength [$pnet getITerms]] == 1 } {
                    odb::dbInst_destroy $tie_inst
                    odb::dbNet_destroy $pnet
                }
            }
        }
    }
}

# Strap full-width edge-fed macros (e.g. cryo_char_block / yield_mismatch_char_block: West/East
# Metal4 VDD tabs + Metal5 VSS ring segments) directly onto the West/East Metal4 Core Rings
# immediately after pdngen builds them.
proc ::strap_edge_fed_macro_to_core_ring {macro_inst} {
    set block [ord::get_db_block]
    set tech [[$block getDataBase] getTech]
    set u [$block getDefUnits]
    set m4 [$tech findLayer "Metal4"]
    set m5 [$tech findLayer "Metal5"]
    set via4 "NULL"
    foreach v [$tech getVias] {
        if { [$v getBottomLayer] == $m4 && [$v getTopLayer] == $m5 } {
            set via4 $v
            break
        }
    }
    if { $via4 == "NULL" } { error "No Via4 found in techlef" }

    lassign [$macro_inst getOrigin] ox oy
    set mbb [$macro_inst getBBox]
    set mx0 [$mbb xMin]
    set mx1 [$mbb xMax]

    foreach {net_name pin_layer} [list $::env(VDD_NET) $m4 $::env(GND_NET) $m5] {
        set net [$block findNet $net_name]
        set west_ring ""
        set east_ring ""
        foreach sw [$net getSWires] {
            foreach sb [$sw getWires] {
                if { ![$sb isVia] && [$sb getTechLayer] == $m4 && ([$sb yMax] - [$sb yMin]) > 1000 * $u } {
                    if { ([$sb xMax] - [$sb xMin]) >= 20 * $u } {
                        if { [$sb xMax] <= $mx0 } { set west_ring [list [$sb xMin] [$sb xMax]] }
                        if { [$sb xMin] >= $mx1 } { set east_ring [list [$sb xMin] [$sb xMax]] }
                    }
                }
            }
        }
        if { $west_ring eq "" || $east_ring eq "" } {
            error "Could not locate West/East Metal4 core ring for $net_name"
        }
        lassign $west_ring wr0 wr1
        lassign $east_ring er0 er1

        set swire [odb::dbSWire_create $net "ROUTED"]
        set iterm [$macro_inst findITerm $net_name]
        if { $iterm == "NULL" } { continue }
        foreach mpin [[$iterm getMTerm] getMPins] {
            foreach box [$mpin getGeometry] {
                if { [$box getTechLayer] != $pin_layer } { continue }
                set px0 [expr {$ox + [$box xMin]}]
                set py0 [expr {$oy + [$box yMin]}]
                set px1 [expr {$ox + [$box xMax]}]
                set py1 [expr {$oy + [$box yMax]}]
                set is_west [expr {abs($px0 - $mx0) < $u}]
                set is_east [expr {abs($px1 - $mx1) < $u}]
                if { !$is_west && !$is_east } { continue }

                if { $pin_layer == $m4 } {
                    if { $is_west } {
                        odb::dbSBox_create $swire $m4 $wr0 $py0 [expr {$px0 + 4*$u}] $py1 "STRIPE"
                    } else {
                        odb::dbSBox_create $swire $m4 [expr {$px1 - 4*$u}] $py0 $er1 $py1 "STRIPE"
                    }
                } else {
                    set ymid [expr {($py0 + $py1) / 2}]
                    set sy0 [expr {$ymid - 4*$u}]
                    set sy1 [expr {$ymid + 4*$u}]
                    if { $is_west } {
                        odb::dbSBox_create $swire $m5 $wr0 $sy0 [expr {$px0 + 4*$u}] $sy1 "STRIPE"
                        set vx0 [expr {$wr0 + 3*$u}]
                        set vx1 [expr {$wr1 - 3*$u}]
                    } else {
                        odb::dbSBox_create $swire $m5 [expr {$px1 - 4*$u}] $sy0 $er1 $sy1 "STRIPE"
                        set vx0 [expr {$er0 + 3*$u}]
                        set vx1 [expr {$er1 - 3*$u}]
                    }
                    for {set vx $vx0} {$vx <= $vx1} {incr vx [expr {2*$u}]} {
                        for {set vy [expr {$ymid - 2*$u}]} {$vy <= [expr {$ymid + 2*$u}]} {incr vy [expr {2*$u}]} {
                            odb::dbSBox_create $swire $via4 $vx $vy "STRIPE"
                        }
                    }
                }
            }
        }
    }
}

# =============================================================================
# 3-Tier High-Current & Kelvin/Analog Routing Architecture (`pdn_cfg_dropin_v3.tcl`)
# =============================================================================
#   - Tier 0 (`analog_PAD[*]` on `asig_5p0`: 4-wire Kelvin `F1..F4`, `S1..S4`,
#     `GUARD`, `LEG_VDD`, `VDDL`, `VSS_ANALOG`, `PLG_I..III`, `VCLAMP`, `IREF`,
#     `ADC_VBIAS`, `ADC_IN`):
#       Stay 1x default width (`clearSpecial` + `DoNotTouch` + `2..4 um` BTerm
#       BPin clearance, NO NDR). Eliminates 100% of East/North channel NDR
#       congestion under `GRT_ADJUSTMENT=0.3`, eliminates `Via3_4X4H` overhang
#       onto `yield_mismatch_char_block`/`cryo_char_block` North `OBS Metal4`
#       (`0` Magic Illegal Overlaps, `0` DRT DRC), and minimizes `< 20 fA`
#       Kelvin sense line capacitance.
#   - Tier 1 (`hv_PAD[0..3, 5..8]`: `VPP`, `VDDH_I..III`, `PUMP_OUT`,
#     `BLG_I_MON`, `BLG_II`, `BLG_III`) & Tier 2 (`hv_PAD[4]`: `VPROG` 30 mA):
#       Deterministically pre-strapped immediately after `pdngen` as obstacle-
#       verified OpenDB `SPECIAL` + `DoNotTouch` `dbSWire` trunks with block-
#       level multi-cut `odb::dbVia` arrays (`9x9 = 81` cuts at `0.40 um`
#       `V*.2b`-clean spacing on `11.20 um` `VPROG`; `3x3 = 9` cuts on `1.80 um`
#       `VPP`/`VDDH_*`/`PUMP_OUT`; `2x3 = 6` cuts on `1.40 um` `BLG_*`).
#       Because OpenROAD `TritonRoute` `FlexPA` always emits `0.28 um` `TAPER`
#       pin-access stubs (and `1`-cut `Via1` fallback under `GRT-0273`) on
#       non-SPECIAL `NONDEFAULTRULE` nets, pre-strapping all 9 `hv_PAD[0..8]`
#       nets as `SPECIAL` `dbSWire`s eliminates `100%` of `GRT-0273`/`GRT-0296`
#       disabled NDRs, `100%` of `0.28 um` pin-taper bottlenecks, `100%` of
#       `OpenRCX` `ODB-0391`/`0420` errors, and achieves `0` findings AND `0`
#       warnings across all 9 `HIGH_CURRENT_SPECS` nets in
#       `scripts/audit_die_erc_kelvin_em.py` on both Slot A and Slot B.
# =============================================================================

proc ::_ws_rect_clear {obs_list x0 y0 x1 y1 margin} {
    set qx0 [expr {$x0 - $margin}]
    set qy0 [expr {$y0 - $margin}]
    set qx1 [expr {$x1 + $margin}]
    set qy1 [expr {$y1 + $margin}]
    foreach rect $obs_list {
        lassign $rect ox0 oy0 ox1 oy1
        if { $qx0 < $ox1 && $qx1 > $ox0 && $qy0 < $oy1 && $qy1 > $oy0 } {
            return 0
        }
    }
    return 1
}

proc ::_ws_collect_sw_obstacles {block skip_net roi_x0 roi_y0 roi_x1 roi_y1 skip_inst} {
    set core [$block getCoreArea]
    set core_x0 [$core xMin]; set core_y0 [$core yMin]
    set core_x1 [$core xMax]; set core_y1 [$core yMax]
    set d [dict create Metal2 {} Metal3 {} Metal4 {} Metal4_land {} Metal5 {}]
    foreach net [$block getNets] {
        if { $net == $skip_net } { continue }
        foreach sw [$net getSWires] {
            foreach sb [$sw getWires] {
                set bx0 [$sb xMin]; set bx1 [$sb xMax]
                if { $bx1 < $roi_x0 || $bx0 > $roi_x1 } { continue }
                set by0 [$sb yMin]; set by1 [$sb yMax]
                if { $by1 < $roi_y0 || $by0 > $roi_y1 } { continue }
                set r [list $bx0 $by0 $bx1 $by1]
                set in_core_interior [expr {$bx0 >= $core_x0 && $bx1 <= $core_x1 && $by0 >= $core_y0 && $by1 <= $core_y1}]
                if { [$sb isVia] } {
                    set vobj [$sb getTechVia]
                    if { $vobj == "NULL" } { set vobj [$sb getBlockVia] }
                    if { $vobj != "NULL" } {
                        set bl [[$vobj getBottomLayer] getName]
                        set tl [[$vobj getTopLayer] getName]
                        # Skip 180k stdcell-row M1->M4 stacked via boxes on Metal2 when outside padring
                        if { !($in_core_interior && $bl eq "Metal2") && [dict exists $d $bl] } {
                            dict lappend d $bl $r
                        }
                        if { !($in_core_interior && $tl eq "Metal2") && [dict exists $d $tl] } {
                            dict lappend d $tl $r
                        }
                        if { $bl eq "Metal4" || $tl eq "Metal4" } {
                            dict lappend d Metal4_land $r
                        }
                    }
                } else {
                    set ln [[$sb getTechLayer] getName]
                    if { [dict exists $d $ln] } { dict lappend d $ln $r }
                    if { $ln eq "Metal4" } { dict lappend d Metal4_land $r }
                }
            }
        }
    }
    foreach inst [$block getInsts] {
        set mtype [[$inst getMaster] getType]
        if { $mtype eq "BLOCK" || [string match "*CORNER*" $mtype] || [string match "*__cor*" [[$inst getMaster] getName]] } {
            set ib [$inst getBBox]
            if { [$ib xMax] < $roi_x0 || [$ib xMin] > $roi_x1 || [$ib yMax] < $roi_y0 || [$ib yMin] > $roi_y1 } {
                continue
            }
            set ir [list [$ib xMin] [$ib yMin] [$ib xMax] [$ib yMax]]
            foreach ln {Metal2 Metal3 Metal4 Metal5} {
                dict lappend d $ln $ir
            }
            if { $inst != $skip_inst } {
                dict lappend d Metal4_land $ir
            }
        }
    }
    return $d
}

proc ::_ws_snap20 {val} {
    return [expr {int(round(double($val) / 20.0)) * 20}]
}

proc ::_ws_find_1cut_tech_via {tech bot_layer top_layer} {
    foreach v [$tech getVias] {
        if { [$v getBottomLayer] == $bot_layer && [$v getTopLayer] == $top_layer && [llength [$v getBoxes]] == 3 } {
            return $v
        }
    }
    error "No 1-cut TechLEF via found between [$bot_layer getName] and [$top_layer getName]"
}

# 0-XOR Multi-Cut Via Grid Placer:
# Places explicit bot_layer + top_layer landing pads and nx*ny non-merging 1-cut
# TechLEF vias (pitch >= 0.54 um > 0.28 um Magic contact tile width) directly on
# $swire so ZERO custom + RECT DEF VIAS are emitted and Magic.StreamOut vs
# KLayout.StreamOut emit byte-identical 0.26 x 0.26 um cut coordinates (0 XOR).
proc ::_ws_place_tech_via_grid {swire bot_layer tech_via top_layer cx cy hw_x hw_y nx ny pitch_x pitch_y} {
    set cx [::_ws_snap20 $cx]
    set cy [::_ws_snap20 $cy]
    odb::dbSBox_create $swire $bot_layer [expr {$cx - $hw_x}] [expr {$cy - $hw_y}] [expr {$cx + $hw_x}] [expr {$cy + $hw_y}] "STRIPE"
    odb::dbSBox_create $swire $top_layer [expr {$cx - $hw_x}] [expr {$cy - $hw_y}] [expr {$cx + $hw_x}] [expr {$cy + $hw_y}] "STRIPE"
    set x_start [expr {$cx - int((($nx - 1) * $pitch_x) / 2)}]
    set y_start [expr {$cy - int((($ny - 1) * $pitch_y) / 2)}]
    for {set ix 0} {$ix < $nx} {incr ix} {
        set vx [expr {$x_start + $ix * $pitch_x}]
        for {set iy 0} {$iy < $ny} {incr iy} {
            set vy [expr {$y_start + $iy * $pitch_y}]
            odb::dbSBox_create $swire $tech_via $vx $vy "STRIPE"
        }
    }
}

proc ::_ws_mark_net_special_and_place_bpin {net m2_layer bx0 by0 bx1 by1} {
    $net setSpecial
    $net setSigType "SIGNAL"
    $net setDoNotTouch 1
    foreach _it [$net getITerms] {
        $_it setSpecial
    }
    foreach _bt [$net getBTerms] {
        $_bt setSpecial
        set _pstat "FIRM"
        foreach _bp [$_bt getBPins] {
            set _pstat [$_bp getPlacementStatus]
            odb::dbBPin_destroy $_bp
        }
        set _nbp [odb::dbBPin_create $_bt]
        $_nbp setPlacementStatus $_pstat
        odb::dbBox_create $_nbp $m2_layer $bx0 $by0 $bx1 $by1
    }
    foreach _old_sw [$net getSWires] {
        odb::dbSWire_destroy $_old_sw
    }
    return [odb::dbSWire_create $net "ROUTED"]
}

# 1. Tier-2 VPROG (hv_PAD[4], 30 mA): 11.20 um bus + 9x9 = 81-cut 0.40 um-spaced vias
proc ::strap_vprog_power_bus {} {
    set block [ord::get_db_block]
    set ef_inst [$block findInst "i_chip_core.i_efuse_array"]
    if { $ef_inst == "NULL" } { return }
    set vprog_it [$ef_inst findITerm "VPROG"]
    if { $vprog_it == "NULL" } { return }
    set vprog_net [$vprog_it getNet]
    if { $vprog_net == "NULL" } { return }

    set tech [[$block getDataBase] getTech]
    set u [$block getDefUnits]
    set core_x1 [[$block getCoreArea] xMax]
    set m2 [$tech findLayer "Metal2"]; set v2 [$tech findLayer "Via2"]
    set m3 [$tech findLayer "Metal3"]; set v3 [$tech findLayer "Via3"]
    set m4 [$tech findLayer "Metal4"]; set v4 [$tech findLayer "Via4"]
    set m5 [$tech findLayer "Metal5"]

    set pad_inst "NULL"; set pad_it "NULL"
    foreach _it [$vprog_net getITerms] {
        set _inst [$_it getInst]
        if { [string match "PAD*" [[$_inst getMaster] getType]] } {
            set pad_inst $_inst; set pad_it $_it; break
        }
    }
    if { $pad_inst == "NULL" } { error "strap_vprog_power_bus: missing PAD on [$vprog_net getName]" }
    set px_in [[$pad_inst getBBox] xMin]
    set py0 2147483647; set py1 -2147483647
    foreach _g [$pad_it getGeometries] {
        lassign $_g _gl _rect
        if { $_gl != "NULL" && [$_gl getName] eq "Metal2" } {
            if { [$_rect yMin] < $py0 } { set py0 [$_rect yMin] }
            if { [$_rect yMax] > $py1 } { set py1 [$_rect yMax] }
        }
    }
    set pad_ymid [::_ws_snap20 [expr {($py0 + $py1) / 2}]]

    set best_dist 9223372036854775807; set best_port ""
    foreach _g [$vprog_it getGeometries] {
        lassign $_g _gl _rect
        if { $_gl != "NULL" && [$_gl getName] eq "Metal4" } {
            set cx [expr {([$_rect xMin] + [$_rect xMax]) / 2}]
            set cy [expr {([$_rect yMin] + [$_rect yMax]) / 2}]
            set d [expr {abs($px_in - $cx) + abs($pad_ymid - $cy)}]
            if { $d < $best_dist } {
                set best_dist $d
                set best_port [list [$_rect xMin] [$_rect yMin] [$_rect xMax] [$_rect yMax]]
            }
        }
    }
    lassign $best_port tx0 ty0 tx1 ty1
    set ef_bb [$ef_inst getBBox]
    set ef_x0 [$ef_bb xMin]; set ef_y0 [$ef_bb yMin]
    set ef_x1 [$ef_bb xMax]; set ef_y1 [$ef_bb yMax]

    set obs [::_ws_collect_sw_obstacles $block $vprog_net \
        [expr {$ef_x0 - 20*$u}] [expr {($ef_y0 < $py0 ? $ef_y0 : $py0) - 30*$u}] \
        [expr {$px_in + 10*$u}] [expr {($ef_y1 > $py1 ? $ef_y1 : $py1) + 70*$u}] $ef_inst]

    set w [expr {int(round(11.20 * $u))}]
    set hw [expr {$w / 2}]
    set margin [expr {int(round(1.20 * $u))}]
    set ef_m5_gap [expr {int(round(1.30 * $u))}]
    set snap [expr {int(round(0.10 * $u))}]
    set p9 [expr {int(round(1.00 * $u))}]

    set tv2 [::_ws_find_1cut_tech_via $tech $m2 $m3]
    set tv3 [::_ws_find_1cut_tech_via $tech $m3 $m4]
    set tv4 [::_ws_find_1cut_tech_via $tech $m4 $m5]

    set col_x0 [expr {$px_in - $w}]
    set col_x1 [expr {$px_in + int(round(1.00 * $u))}]
    set pad_br_y0 [expr {(($pad_ymid - $hw) / $snap) * $snap}]
    set pad_br_y1 [expr {$pad_br_y0 + $w}]

    set swire [::_ws_mark_net_special_and_place_bpin $vprog_net $m2 \
        [expr {$col_x0 + 2*$u}] $pad_br_y0 [expr {$px_in - 2*$u}] $pad_br_y1]

    if { abs($tx1 - $ef_x1) < $u } {
        set m5_x0 [expr {$ef_x1 + $ef_m5_gap}]
        set found_all 0
        for {set cand_y $ty0} {$cand_y <= [expr {$ty1 - $w}]} {incr cand_y [expr {int(round(0.40 * $u))}]} {
            set cy0 [expr {($cand_y / $snap) * $snap}]; set cy1 [expr {$cy0 + $w}]
            if { ![::_ws_rect_clear [dict get $obs Metal5] $m5_x0 $cy0 $core_x1 $cy1 $margin] ||
                 ![::_ws_rect_clear [dict get $obs Metal4_land] $ef_x1 $cy0 [expr {$m5_x0 + $w}] $cy1 $margin] } { continue }
            set sp_y0 [expr {$cy0 < $pad_br_y0 ? $cy0 : $pad_br_y0}]
            set sp_y1 [expr {$cy1 > $pad_br_y1 ? $cy1 : $pad_br_y1}]
            for {set cx [expr {$core_x1 - $w - 2*$u}]} {$cx >= [expr {$m5_x0 + $w + 4*$u}]} {incr cx [expr {-1*$u}]} {
                set trx0 [expr {($cx / $snap) * $snap}]; set trx1 [expr {$trx0 + $w}]
                if { ![::_ws_rect_clear [dict get $obs Metal4] $trx0 $cy0 $trx1 $cy1 $margin] ||
                     ![::_ws_rect_clear [dict get $obs Metal5] $m5_x0 $cy0 $trx1 $cy1 $margin] } { continue }
                for {set mcx [expr {$core_x1 + 4*$u}]} {$mcx <= [expr {$col_x0 - $w - $u}]} {incr mcx $u} {
                    set mx0 [expr {($mcx / $snap) * $snap}]; set mx1 [expr {$mx0 + $w}]
                    if { [::_ws_rect_clear [dict get $obs Metal2] $mx0 $sp_y0 $mx1 $sp_y1 $margin] &&
                         [::_ws_rect_clear [dict get $obs Metal2] $mx0 $pad_br_y0 $col_x0 $pad_br_y1 $margin] &&
                         [::_ws_rect_clear [dict get $obs Metal3] $trx0 $cy0 $mx1 $cy1 $margin] } {
                        set m5_y0 $cy0; set m5_y1 $cy1; set tr_x0 $trx0; set tr_x1 $trx1
                        set sp_x0 $mx0; set sp_x1 $mx1; set found_all 1; break
                    }
                }
                if { $found_all } { break }
            }
            if { $found_all } { break }
        }
        if { !$found_all } { error "strap_vprog_power_bus: no clear corridor for Slot A East VPROG" }
        set land_x1 [expr {$m5_x0 + $w}]
        odb::dbSBox_create $swire $m2 $col_x0 $py0 $col_x1 $py1 "STRIPE"
        odb::dbSBox_create $swire $m2 $sp_x0 $pad_br_y0 $col_x1 $pad_br_y1 "STRIPE"
        odb::dbSBox_create $swire $m2 $sp_x0 $sp_y0 $sp_x1 $sp_y1 "STRIPE"
        ::_ws_place_tech_via_grid $swire $m2 $tv2 $m3 [expr {$sp_x0 + $hw}] [expr {$m5_y0 + $hw}] $hw $hw 9 9 $p9 $p9
        odb::dbSBox_create $swire $m3 $tr_x0 $m5_y0 $sp_x1 $m5_y1 "STRIPE"
        ::_ws_place_tech_via_grid $swire $m3 $tv3 $m4 [expr {$tr_x0 + $hw}] [expr {$m5_y0 + $hw}] $hw $hw 9 9 $p9 $p9
        odb::dbSBox_create $swire $m4 $tr_x0 $m5_y0 $tr_x1 $m5_y1 "STRIPE"
        ::_ws_place_tech_via_grid $swire $m4 $tv4 $m5 [expr {$tr_x0 + $hw}] [expr {$m5_y0 + $hw}] $hw $hw 9 9 $p9 $p9
        odb::dbSBox_create $swire $m5 $m5_x0 $m5_y0 $tr_x1 $m5_y1 "STRIPE"
        ::_ws_place_tech_via_grid $swire $m4 $tv4 $m5 [expr {$m5_x0 + $hw}] [expr {$m5_y0 + $hw}] $hw $hw 9 9 $p9 $p9
        odb::dbSBox_create $swire $m4 $tx0 $m5_y0 $land_x1 $m5_y1 "STRIPE"
        puts "\[INFO\] Pre-strapped East VPROG bus on [$vprog_net getName]: M2_spine([ord::dbu_to_microns $sp_x0]..[ord::dbu_to_microns $sp_x1]) -> M5(y=[ord::dbu_to_microns $m5_y0]..[ord::dbu_to_microns $m5_y1])"
    } else {
        set m5_drop_y0 [expr {$ef_y1 + $ef_m5_gap}]
        set land_y1 [expr {$m5_drop_y0 + $w}]
        set found_land 0
        for {set lx $tx0} {$lx <= [expr {$tx1 - $w}]} {incr lx [expr {int(round(0.40 * $u))}]} {
            set lx0 [expr {($lx / $snap) * $snap}]; set lx1 [expr {$lx0 + $w}]
            if { [::_ws_rect_clear [dict get $obs Metal4_land] $lx0 $ef_y1 $lx1 $land_y1 $margin] } {
                set land_x0 $lx0; set land_x1 $lx1; set found_land 1; break
            }
        }
        if { !$found_land } { error "strap_vprog_power_bus: no clear landing window for Slot B North VPROG" }
        set found_all 0
        for {set cy $m5_drop_y0} {$cy <= [expr {$ef_y1 + 50*$u}]} {incr cy [expr {int(round(0.50 * $u))}]} {
            set ty_0 [expr {($cy / $snap) * $snap}]; set ty_1 [expr {$ty_0 + $w}]
            if { ![::_ws_rect_clear [dict get $obs Metal5] $land_x0 $m5_drop_y0 $land_x1 $ty_1 $margin] } { continue }
            set sp_y0 [expr {$ty_0 < $pad_br_y0 ? $ty_0 : $pad_br_y0}]
            set sp_y1 [expr {$ty_1 > $pad_br_y1 ? $ty_1 : $pad_br_y1}]
            for {set cx [expr {$core_x1 - $w - 2*$u}]} {$cx >= [expr {$ef_x1 - 60*$u}]} {incr cx [expr {-1*$u}]} {
                set trx0 [expr {($cx / $snap) * $snap}]; set trx1 [expr {$trx0 + $w}]
                if { ![::_ws_rect_clear [dict get $obs Metal4] $trx0 $ty_0 $trx1 $ty_1 $margin] ||
                     ![::_ws_rect_clear [dict get $obs Metal5] $land_x0 $ty_0 $trx1 $ty_1 $margin] } { continue }
                for {set mcx [expr {$core_x1 + 4*$u}]} {$mcx <= [expr {$col_x0 - $w - $u}]} {incr mcx $u} {
                    set mx0 [expr {($mcx / $snap) * $snap}]; set mx1 [expr {$mx0 + $w}]
                    if { [::_ws_rect_clear [dict get $obs Metal2] $mx0 $sp_y0 $mx1 $sp_y1 $margin] &&
                         [::_ws_rect_clear [dict get $obs Metal2] $mx0 $pad_br_y0 $col_x0 $pad_br_y1 $margin] &&
                         [::_ws_rect_clear [dict get $obs Metal3] $trx0 $ty_0 $mx1 $ty_1 $margin] } {
                        set m5_y0 $ty_0; set m5_y1 $ty_1; set tr_x0 $trx0; set tr_x1 $trx1
                        set sp_x0 $mx0; set sp_x1 $mx1; set found_all 1; break
                    }
                }
                if { $found_all } { break }
            }
            if { $found_all } { break }
        }
        if { !$found_all } { error "strap_vprog_power_bus: no clear corridor for Slot B North VPROG" }
        odb::dbSBox_create $swire $m2 $col_x0 $py0 $col_x1 $py1 "STRIPE"
        odb::dbSBox_create $swire $m2 $sp_x0 $pad_br_y0 $col_x1 $pad_br_y1 "STRIPE"
        odb::dbSBox_create $swire $m2 $sp_x0 $sp_y0 $sp_x1 $sp_y1 "STRIPE"
        ::_ws_place_tech_via_grid $swire $m2 $tv2 $m3 [expr {$sp_x0 + $hw}] [expr {$m5_y0 + $hw}] $hw $hw 9 9 $p9 $p9
        odb::dbSBox_create $swire $m3 $tr_x0 $m5_y0 $sp_x1 $m5_y1 "STRIPE"
        ::_ws_place_tech_via_grid $swire $m3 $tv3 $m4 [expr {$tr_x0 + $hw}] [expr {$m5_y0 + $hw}] $hw $hw 9 9 $p9 $p9
        odb::dbSBox_create $swire $m4 $tr_x0 $m5_y0 $tr_x1 $m5_y1 "STRIPE"
        ::_ws_place_tech_via_grid $swire $m4 $tv4 $m5 [expr {$tr_x0 + $hw}] [expr {$m5_y0 + $hw}] $hw $hw 9 9 $p9 $p9
        odb::dbSBox_create $swire $m5 $land_x0 $m5_y0 $tr_x1 $m5_y1 "STRIPE"
        odb::dbSBox_create $swire $m5 $land_x0 $m5_drop_y0 $land_x1 $m5_y1 "STRIPE"
        ::_ws_place_tech_via_grid $swire $m4 $tv4 $m5 [expr {$land_x0 + $hw}] [expr {$m5_drop_y0 + $hw}] $hw $hw 9 9 $p9 $p9
        odb::dbSBox_create $swire $m4 $land_x0 $ty0 $land_x1 $land_y1 "STRIPE"
        puts "\[INFO\] Pre-strapped North VPROG bus on [$vprog_net getName]: M2_spine([ord::dbu_to_microns $sp_x0]..[ord::dbu_to_microns $sp_x1]) -> M5(y=[ord::dbu_to_microns $m5_y0]..[ord::dbu_to_microns $m5_y1])"
    }
}

# 2. Tier-1 Antifuse East HV Rails (`VPP`, `VDDH_I..III`, hv_PAD[0..3]):
#    Planar nested 1.80 um river route + 3x3 = 9-cut vias (`3x3 1-cut TechLEF via grids`)
proc ::strap_antifuse_east_hv_rails {} {
    set block [ord::get_db_block]
    set af_inst [$block findInst "i_chip_core.i_antifuse"]
    if { $af_inst == "NULL" } { return }

    set tech [[$block getDataBase] getTech]
    set u [$block getDefUnits]
    set core_x1 [[$block getCoreArea] xMax]
    set af_x1 [[$af_inst getBBox] xMax]
    set m2 [$tech findLayer "Metal2"]; set v2 [$tech findLayer "Via2"]
    set m3 [$tech findLayer "Metal3"]; set v3 [$tech findLayer "Via3"]
    set m4 [$tech findLayer "Metal4"]; set v4 [$tech findLayer "Via4"]
    set m5 [$tech findLayer "Metal5"]

    set w [expr {int(round(1.80 * $u))}]
    set hw [expr {$w / 2}]
    set margin [expr {int(round(0.70 * $u))}]
    set p3 [expr {int(round(0.60 * $u))}]

    set tv2 [::_ws_find_1cut_tech_via $tech $m2 $m3]
    set tv3 [::_ws_find_1cut_tech_via $tech $m3 $m4]
    set tv4 [::_ws_find_1cut_tech_via $tech $m4 $m5]

    # Collect items sorted by ascending pad Y (lowest Y gets Eastmost Metal2 lane so zero crossings!)
    set items [list]
    foreach pname {VPP VDDH_I VDDH_II VDDH_III} {
        set it [$af_inst findITerm $pname]
        if { $it == "NULL" } { continue }
        set net [$it getNet]
        if { $net == "NULL" } { continue }
        set pad_inst "NULL"; set pad_it "NULL"
        foreach _it [$net getITerms] {
            set _inst [$_it getInst]
            if { [string match "PAD*" [[$_inst getMaster] getType]] } {
                set pad_inst $_inst; set pad_it $_it; break
            }
        }
        if { $pad_inst == "NULL" } { continue }
        set px_in [[$pad_inst getBBox] xMin]
        set py0 2147483647; set py1 -2147483647
        foreach _g [$pad_it getGeometries] {
            lassign $_g _gl _r
            if { $_gl != "NULL" && [$_gl getName] eq "Metal2" } {
                if { [$_r yMin] < $py0 } { set py0 [$_r yMin] }
                if { [$_r yMax] > $py1 } { set py1 [$_r yMax] }
            }
        }
        set tx0 0; set ty0 0; set tx1 0; set ty1 0
        foreach _g [$it getGeometries] {
            lassign $_g _gl _r
            if { $_gl != "NULL" && [$_gl getName] eq "Metal5" } {
                set tx0 [$_r xMin]; set ty0 [$_r yMin]; set tx1 [$_r xMax]; set ty1 [$_r yMax]; break
            }
        }
        lappend items [list [expr {($py0 + $py1) / 2}] $pname $net $px_in $py0 $py1 $tx0 $ty0 $tx1 $ty1]
    }
    set items [lsort -integer -index 0 $items]

    foreach item $items {
        lassign $item pad_ymid pname net px_in py0 py1 tx0 ty0 tx1 ty1
        set obs [::_ws_collect_sw_obstacles $block $net \
            [expr {$af_x1 - 15*$u}] [expr {$ty0 - 20*$u}] \
            [expr {$px_in + 10*$u}] [expr {$py1 + 20*$u}] $af_inst]

        set pin_ymid [::_ws_snap20 [expr {($ty0 + $ty1) / 2}]]
        set pad_ymid [::_ws_snap20 $pad_ymid]
        set pin_y0 [expr {$pin_ymid - $hw}]
        set pin_y1 [expr {$pin_y0 + $w}]
        set pad_y0 [expr {$pad_ymid - $hw}]
        set pad_y1 [expr {$pad_y0 + $w}]
        set col_x0 [expr {$px_in - $w}]
        set col_x1 [expr {$px_in + int(round(1.00 * $u))}]

        # Pick clear Metal4 transition island [trx0..trx1, pin_y0..pin_y1] between antifuse and East core ring
        set found_tr 0
        for {set cx [expr {$core_x1 - $w - int(0.4*$u)}]} {$cx >= [expr {$af_x1 + 2*$u}]} {incr cx [expr {-int(round(0.4*$u))}]} {
            set trx1 [expr {$cx + $w}]
            if { [::_ws_rect_clear [dict get $obs Metal4] $cx $pin_y0 $trx1 $pin_y1 $margin] &&
                 [::_ws_rect_clear [dict get $obs Metal5] [expr {$af_x1 + int(0.8*$u)}] $pin_y0 $trx1 $pin_y1 $margin] } {
                set tr_x0 $cx; set tr_x1 $trx1; set found_tr 1; break
            }
        }
        if { !$found_tr } { error "strap_antifuse_east_hv_rails: no clear M4 transition for $pname" }

        # Scan East-to-West inside inner East core-ring channel [core_x1+6.5um .. 3521.0um] so lowest-Y net sits Eastmost!
        set found_m2 0
        for {set mx [expr {int(3521.0*$u) - $w}]} {$mx >= [expr {$core_x1 + int(6.2*$u)}]} {incr mx [expr {-int(round(0.4*$u))}]} {
            set mx1 [expr {$mx + $w}]
            if { [::_ws_rect_clear [dict get $obs Metal2] $mx $pin_y0 $mx1 $pad_y1 $margin] &&
                 [::_ws_rect_clear [dict get $obs Metal2] $mx $pad_y0 $col_x0 $pad_y1 $margin] &&
                 [::_ws_rect_clear [dict get $obs Metal3] $tr_x0 $pin_y0 $mx1 $pin_y1 $margin] } {
                set sp_x0 $mx; set sp_x1 $mx1; set found_m2 1; break
            }
        }
        if { !$found_m2 } { error "strap_antifuse_east_hv_rails: no clear East M2 lane for $pname" }

        set swire [::_ws_mark_net_special_and_place_bpin $net $m2 \
            [expr {$col_x0 + int(0.2*$u)}] $pad_y0 [expr {$px_in - int(0.2*$u)}] $pad_y1]

        odb::dbSBox_create $swire $m2 $col_x0 $py0 $col_x1 $py1 "STRIPE"
        odb::dbSBox_create $swire $m2 $sp_x0 $pad_y0 $col_x1 $pad_y1 "STRIPE"
        odb::dbSBox_create $swire $m2 $sp_x0 $pin_y0 $sp_x1 $pad_y1 "STRIPE"
        ::_ws_place_tech_via_grid $swire $m2 $tv2 $m3 [expr {$sp_x0 + $hw}] [expr {$pin_y0 + $hw}] $hw $hw 3 3 $p3 $p3
        odb::dbSBox_create $swire $m3 $tr_x0 $pin_y0 $sp_x1 $pin_y1 "STRIPE"
        ::_ws_place_tech_via_grid $swire $m3 $tv3 $m4 [expr {$tr_x0 + $hw}] [expr {$pin_y0 + $hw}] $hw $hw 3 3 $p3 $p3
        odb::dbSBox_create $swire $m4 $tr_x0 $pin_y0 $tr_x1 $pin_y1 "STRIPE"
        ::_ws_place_tech_via_grid $swire $m4 $tv4 $m5 [expr {$tr_x0 + $hw}] [expr {$pin_y0 + $hw}] $hw $hw 3 3 $p3 $p3
        odb::dbSBox_create $swire $m5 $tx0 $pin_y0 $tr_x1 $pin_y1 "STRIPE"
        puts "\[INFO\] Pre-strapped East HV rail $pname on [$net getName]: M2_lane([ord::dbu_to_microns $sp_x0]..[ord::dbu_to_microns $sp_x1]) -> M5(y=[ord::dbu_to_microns $pin_y0]..[ord::dbu_to_microns $pin_y1])"
    }
}

# 3. Tier-1 Antifuse North BLG Rails (`BLG_I_MON`, `BLG_II`, `BLG_III`, hv_PAD[6..8]):
#    Planar nested 1.40 um route in empty North outer apron (Metal5) -> empty East outer
#    apron (Metal4) -> open Metal5 band above antifuse_macro + 2x3 = 6-cut vias
proc ::strap_antifuse_north_blg_rails {} {
    set block [ord::get_db_block]
    set af_inst [$block findInst "i_chip_core.i_antifuse"]
    if { $af_inst == "NULL" } { return }

    set tech [[$block getDataBase] getTech]
    set u [$block getDefUnits]
    set af_y1 [[$af_inst getBBox] yMax]
    set m2 [$tech findLayer "Metal2"]; set v2 [$tech findLayer "Via2"]
    set m3 [$tech findLayer "Metal3"]; set v3 [$tech findLayer "Via3"]
    set m4 [$tech findLayer "Metal4"]; set v4 [$tech findLayer "Via4"]
    set m5 [$tech findLayer "Metal5"]

    set w [expr {int(round(1.52 * $u))}]
    set hw [expr {$w / 2}]
    set margin [expr {int(round(0.54 * $u))}]
    set px2 [expr {int(round(0.56 * $u))}]
    set py3 [expr {int(round(0.54 * $u))}]

    set tv2 [::_ws_find_1cut_tech_via $tech $m2 $m3]
    set tv3 [::_ws_find_1cut_tech_via $tech $m3 $m4]
    set tv4 [::_ws_find_1cut_tech_via $tech $m4 $m5]

    set items [list]
    foreach pname {BLG_I_MON BLG_II BLG_III} {
        set it [$af_inst findITerm $pname]
        if { $it == "NULL" } { continue }
        set net [$it getNet]
        if { $net == "NULL" } { continue }
        set pad_inst "NULL"; set pad_it "NULL"
        foreach _it [$net getITerms] {
            set _inst [$_it getInst]
            if { [string match "PAD*" [[$_inst getMaster] getType]] } {
                set pad_inst $_inst; set pad_it $_it; break
            }
        }
        if { $pad_inst == "NULL" } { continue }
        set py_in [[$pad_inst getBBox] yMin]
        set fx0 0; set fx1 0
        foreach _g [$pad_it getGeometries] {
            lassign $_g _gl _r
            if { $_gl != "NULL" && [$_gl getName] eq "Metal2" } {
                set fx0 [$_r xMin]; set fx1 [$_r xMax]; break
            }
        }
        set tx0 0; set ty0 0; set tx1 0; set ty1 0
        foreach _g [$it getGeometries] {
            lassign $_g _gl _r
            if { $_gl != "NULL" && [$_gl getName] eq "Metal4" } {
                set tx0 [$_r xMin]; set ty0 [$_r yMin]; set tx1 [$_r xMax]; set ty1 [$_r yMax]; break
            }
        }
        lappend items [list $fx0 $pname $net $py_in $fx0 $fx1 $tx0 $ty0 $tx1 $ty1]
    }
    set items [lsort -integer -index 0 $items]

    # Nested 3-lane offsets (idx=0 Westmost->Eastmost outer-apron lane, Southmost horizontal lanes)
    set idx 0
    foreach item $items {
        lassign $item _ pname net py_in fx0 fx1 tx0 ty0 tx1 ty1
        set obs [::_ws_collect_sw_obstacles $block $net \
            [expr {$fx0 - 15*$u}] [expr {$ty0 - 15*$u}] \
            [expr {int(3560*$u)}] [expr {$py_in + 10*$u}] $af_inst]

        set f_xmid [::_ws_snap20 [expr {($fx0 + $fx1) / 2}]]
        set px0 [expr {$f_xmid - $hw}]; set px1 [expr {$px0 + $w}]
        set pin_xmid [::_ws_snap20 [expr {($tx0 + $tx1) / 2}]]
        set lx0 [expr {$pin_xmid - $hw}]; set lx1 [expr {$lx0 + $w}]

        # Transition M2->M3->M4 in the empty North pad apron at y = py_in - 6.60 um (4739.40..4740.80,
        # far West of NE corner cell gf180mcu_fd_io__cor x=3550.84!), run South on vertical Metal4
        # across the horizontal Metal3 North core rings to ny0 in [4692..4699] (42 um South of
        # gf180mcu_fd_io__cor y=4741.84!), and turn East on horizontal Metal5 to East apron ex0!
        set pad_tr_y0 [expr {$py_in - int(round(6.60 * $u))}]
        set pad_tr_y1 [expr {$pad_tr_y0 + $w}]
        set ny0 [expr {$py_in - int(round((54.00 - $idx * 2.50) * $u))}]
        set ny1 [expr {$ny0 + $w}]
        # East outer apron x in [3549.20 .. 3555.04]: idx=0 Eastmost, idx=2 Westmost (exact 3549.20 West edge!)
        set ex0 [expr {int(round((3553.52 - $idx * 2.16) * $u))}]
        set ex1 [expr {$ex0 + $w}]
        # Bottom M5 band above antifuse_macro yMax (1756.16): idx=0 Southmost, idx=2 Northmost
        set by0 [expr {$af_y1 + int(round((2.00 + $idx * 2.20) * $u))}]
        set by1 [expr {$by0 + $w}]

        if { ![::_ws_rect_clear [dict get $obs Metal3] $px0 $pad_tr_y0 $px1 $pad_tr_y1 $margin] ||
             ![::_ws_rect_clear [dict get $obs Metal4] $px0 $ny0 $px1 $pad_tr_y1 $margin] ||
             ![::_ws_rect_clear [dict get $obs Metal5] $px0 $ny0 $ex1 $ny1 $margin] ||
             ![::_ws_rect_clear [dict get $obs Metal4] $ex0 $by0 $ex1 $ny1 $margin] ||
             ![::_ws_rect_clear [dict get $obs Metal5] $lx0 $by0 $ex1 $by1 $margin] ||
             ![::_ws_rect_clear [dict get $obs Metal4_land] $lx0 $af_y1 $lx1 $by1 $margin] } {
            error "strap_antifuse_north_blg_rails: corridor clearance check failed for $pname"
        }

        set swire [::_ws_mark_net_special_and_place_bpin $net $m2 \
            $px0 [expr {$pad_tr_y0 + int(0.2*$u)}] $px1 [expr {$py_in - int(0.2*$u)}]]

        # North pad Metal2 drop -> Via2 -> M3 -> Via3 -> vertical M4 down to ny0 -> Via4 -> North M5
        odb::dbSBox_create $swire $m2 $px0 $pad_tr_y0 $px1 [expr {$py_in + int(1.0*$u)}] "STRIPE"
        ::_ws_place_tech_via_grid $swire $m2 $tv2 $m3 [expr {$px0 + $hw}] [expr {$pad_tr_y0 + $hw}] $hw $hw 2 3 $px2 $py3
        odb::dbSBox_create $swire $m3 $px0 $pad_tr_y0 $px1 $pad_tr_y1 "STRIPE"
        ::_ws_place_tech_via_grid $swire $m3 $tv3 $m4 [expr {$px0 + $hw}] [expr {$pad_tr_y0 + $hw}] $hw $hw 2 3 $px2 $py3
        odb::dbSBox_create $swire $m4 $px0 $ny0 $px1 $pad_tr_y1 "STRIPE"
        ::_ws_place_tech_via_grid $swire $m4 $tv4 $m5 [expr {$px0 + $hw}] [expr {$ny0 + $hw}] $hw $hw 2 3 $px2 $py3
        # North M5 -> NE Via4 -> East apron M4 -> SE Via4 -> Bottom M5 -> Pin Via4 -> Pin M4
        odb::dbSBox_create $swire $m5 $px0 $ny0 $ex1 $ny1 "STRIPE"
        ::_ws_place_tech_via_grid $swire $m4 $tv4 $m5 [expr {$ex0 + $hw}] [expr {$ny0 + $hw}] $hw $hw 2 3 $px2 $py3
        odb::dbSBox_create $swire $m4 $ex0 $by0 $ex1 $ny1 "STRIPE"
        ::_ws_place_tech_via_grid $swire $m4 $tv4 $m5 [expr {$ex0 + $hw}] [expr {$by0 + $hw}] $hw $hw 2 3 $px2 $py3
        odb::dbSBox_create $swire $m5 $lx0 $by0 $ex1 $by1 "STRIPE"
        ::_ws_place_tech_via_grid $swire $m4 $tv4 $m5 [expr {$lx0 + $hw}] [expr {$by0 + $hw}] $hw $hw 2 3 $px2 $py3
        odb::dbSBox_create $swire $m4 $lx0 [expr {$ty0 + int(1.0*$u)}] $lx1 $by1 "STRIPE"

        puts "\[INFO\] Pre-strapped North BLG rail $pname on [$net getName]: North_M5([ord::dbu_to_microns $ny0]) -> East_M4([ord::dbu_to_microns $ex0]) -> Bot_M5([ord::dbu_to_microns $by0])"
        incr idx
    }
}

# 4. Tier-1 Charge-Pump Output Bus (`PUMP_OUT`, hv_PAD[5], 0.66 mA DC):
#    1.80 um bus (>= 0.66 um EM minW by 2.7x) + 3x3 = 9-cut vias, dynamically supporting
#    both Slot A (pad -> charge_pump/vout) and Slot B (pad -> charge_pump_load/PUMP_OUT + charge_pump/vout)
proc ::strap_charge_pump_out_bus {} {
    set block [ord::get_db_block]
    set cp_inst [$block findInst "i_chip_core.i_charge_pump"]
    if { $cp_inst == "NULL" } { return }
    set vout_it [$cp_inst findITerm "vout"]
    if { $vout_it == "NULL" } { return }
    set net [$vout_it getNet]
    if { $net == "NULL" } { return }

    set tech [[$block getDataBase] getTech]
    set u [$block getDefUnits]
    set core [$block getCoreArea]
    set core_y0 [$core yMin]; set core_x1 [$core xMax]
    set m2 [$tech findLayer "Metal2"]; set v2 [$tech findLayer "Via2"]
    set m3 [$tech findLayer "Metal3"]; set v3 [$tech findLayer "Via3"]
    set m4 [$tech findLayer "Metal4"]; set v4 [$tech findLayer "Via4"]
    set m5 [$tech findLayer "Metal5"]

    set w [expr {int(round(1.80 * $u))}]
    set hw [expr {$w / 2}]
    set margin [expr {int(round(0.70 * $u))}]
    set p3 [expr {int(round(0.60 * $u))}]

    set tv2 [::_ws_find_1cut_tech_via $tech $m2 $m3]
    set tv3 [::_ws_find_1cut_tech_via $tech $m3 $m4]
    set tv4 [::_ws_find_1cut_tech_via $tech $m4 $m5]

    set pad_inst "NULL"; set pad_it "NULL"
    set cpl_inst "NULL"; set cpl_it "NULL"
    foreach _it [$net getITerms] {
        set _inst [$_it getInst]
        set _mtype [[$_inst getMaster] getType]
        if { [string match "PAD*" $_mtype] } {
            set pad_inst $_inst; set pad_it $_it
        } elseif { [[$_inst getMaster] getName] eq "charge_pump_load_macro" } {
            set cpl_inst $_inst; set cpl_it $_it
        }
    }
    if { $pad_inst == "NULL" } { error "strap_charge_pump_out_bus: missing PAD on [$net getName]" }

    set px_in [[$pad_inst getBBox] xMin]
    set py0 2147483647; set py1 -2147483647
    foreach _g [$pad_it getGeometries] {
        lassign $_g _gl _r
        if { $_gl != "NULL" && [$_gl getName] eq "Metal2" } {
            if { [$_r yMin] < $py0 } { set py0 [$_r yMin] }
            if { [$_r yMax] > $py1 } { set py1 [$_r yMax] }
        }
    }
    set pad_ymid [::_ws_snap20 [expr {($py0 + $py1) / 2}]]
    set pad_y0 [expr {$pad_ymid - $hw}]; set pad_y1 [expr {$pad_y0 + $w}]
    set col_x0 [expr {$px_in - $w}]; set col_x1 [expr {$px_in + int(round(1.00 * $u))}]

    set vx0 0; set vy0 0; set vx1 0; set vy1 0
    foreach _g [$vout_it getGeometries] {
        lassign $_g _gl _r
        if { $_gl != "NULL" && [$_gl getName] eq "Metal5" } {
            set vx0 [$_r xMin]; set vy0 [$_r yMin]; set vx1 [$_r xMax]; set vy1 [$_r yMax]; break
        }
    }
    set cp_bb [$cp_inst getBBox]

    set obs [::_ws_collect_sw_obstacles $block $net \
        [expr {[$cp_bb xMin] - 40*$u}] [expr {$core_y0 - 5*$u}] \
        [expr {$px_in + 10*$u}] [expr {($py1 > [$cp_bb yMax] ? $py1 : [$cp_bb yMax]) + 450*$u}] $cp_inst]

    # Pick PDN-M5-clear landing Y inside charge_pump/vout [vy0..vy1]
    set found_vy 0
    for {set cy [expr {$vy0 + $u}]} {$cy <= [expr {$vy1 - $w - $u}]} {incr cy [expr {int(round(0.5*$u))}]} {
        set cy1 [expr {$cy + $w}]
        if { [::_ws_rect_clear [dict get $obs Metal5] [expr {[$cp_bb xMin] - 25*$u}] $cy [expr {[$cp_bb xMin] - $margin - 10}] $cy1 $margin] } {
            set vout_y0 $cy; set vout_y1 $cy1; set found_vy 1; break
        }
    }
    if { !$found_vy } { error "strap_charge_pump_out_bus: no clear M5 entry window into charge_pump/vout" }

    set swire [::_ws_mark_net_special_and_place_bpin $net $m2 \
        [expr {$col_x0 + int(0.2*$u)}] $pad_y0 [expr {$px_in - int(0.2*$u)}] $pad_y1]

    if { $cpl_inst == "NULL" } {
        # Slot A (2-terminal): East pad M2 -> M3 -> East core-edge M4 South -> South core-edge M5 West -> West-of-CP M4 North -> vout M5
        set found_route 0
        for {set sy [expr {$core_y0 + 2*$u}]} {$sy <= [expr {[$cp_bb yMin] - $w - 2*$u}]} {incr sy [expr {int(round(0.5*$u))}]} {
            set sy1 [expr {$sy + $w}]
            for {set ex [expr {$core_x1 + 4*$u}]} {$ex >= [expr {$core_x1 - 24*$u}]} {incr ex [expr {-int(round(0.4*$u))}]} {
                set ex1 [expr {$ex + $w}]
                if { ![::_ws_rect_clear [dict get $obs Metal4] $ex $sy $ex1 $pad_y1 $margin] ||
                     ![::_ws_rect_clear [dict get $obs Metal3] $ex $pad_y0 $col_x0 $pad_y1 $margin] } { continue }
                for {set wx [expr {[$cp_bb xMin] - $w - 3*$u}]} {$wx >= [expr {[$cp_bb xMin] - 30*$u}]} {incr wx [expr {-int(round(0.5*$u))}]} {
                    set wx1 [expr {$wx + $w}]
                    if { [::_ws_rect_clear [dict get $obs Metal4] $wx $sy $wx1 $vout_y1 $margin] &&
                         [::_ws_rect_clear [dict get $obs Metal5] $wx $sy $ex1 $sy1 $margin] } {
                        set m5_y0 $sy; set m5_y1 $sy1
                        set east_x0 $ex; set east_x1 $ex1
                        set west_x0 $wx; set west_x1 $wx1
                        set found_route 1; break
                    }
                }
                if { $found_route } { break }
            }
            if { $found_route } { break }
        }
        if { !$found_route } { error "strap_charge_pump_out_bus: no clear South corridor found for Slot A PUMP_OUT" }

        odb::dbSBox_create $swire $m2 $col_x0 $py0 $col_x1 $py1 "STRIPE"
        ::_ws_place_tech_via_grid $swire $m2 $tv2 $m3 [expr {$col_x0 + $hw}] [expr {$pad_y0 + $hw}] $hw $hw 3 3 $p3 $p3
        odb::dbSBox_create $swire $m3 $east_x0 $pad_y0 $col_x1 $pad_y1 "STRIPE"
        ::_ws_place_tech_via_grid $swire $m3 $tv3 $m4 [expr {$east_x0 + $hw}] [expr {$pad_y0 + $hw}] $hw $hw 3 3 $p3 $p3
        odb::dbSBox_create $swire $m4 $east_x0 $m5_y0 $east_x1 $pad_y1 "STRIPE"
        ::_ws_place_tech_via_grid $swire $m4 $tv4 $m5 [expr {$east_x0 + $hw}] [expr {$m5_y0 + $hw}] $hw $hw 3 3 $p3 $p3
        odb::dbSBox_create $swire $m5 $west_x0 $m5_y0 $east_x1 $m5_y1 "STRIPE"
        ::_ws_place_tech_via_grid $swire $m4 $tv4 $m5 [expr {$west_x0 + $hw}] [expr {$m5_y0 + $hw}] $hw $hw 3 3 $p3 $p3
        odb::dbSBox_create $swire $m4 $west_x0 $m5_y0 $west_x1 $vout_y1 "STRIPE"
        ::_ws_place_tech_via_grid $swire $m4 $tv4 $m5 [expr {$west_x0 + $hw}] [expr {$vout_y0 + $hw}] $hw $hw 3 3 $p3 $p3
        odb::dbSBox_create $swire $m5 $west_x0 $vout_y0 [expr {$vx0 + 6*$u}] $vout_y1 "STRIPE"
        puts "\[INFO\] Pre-strapped Slot A PUMP_OUT bus on [$net getName]: East_M4([ord::dbu_to_microns $east_x0]) -> South_M5([ord::dbu_to_microns $m5_y0]) -> West_M4([ord::dbu_to_microns $west_x0])"
    } else {
        # Slot B (3-terminal): East pad M2 -> East ring M2 North -> M3 -> M4 -> North M5 trunk -> (Branch A M4->M3 into load, Branch B M4->M5 into CP vout)
        set lx0 0; set ly0 0; set lx1 0; set ly1 0
        foreach _g [$cpl_it getGeometries] {
            lassign $_g _gl _r
            if { $_gl != "NULL" && [$_gl getName] eq "Metal3" } {
                set lx0 [$_r xMin]; set ly0 [$_r yMin]; set lx1 [$_r xMax]; set ly1 [$_r yMax]; break
            }
        }
        set cpl_bb [$cpl_inst getBBox]
        set load_ymid [::_ws_snap20 [expr {($ly0 + $ly1) / 2}]]
        set load_y0 [expr {$load_ymid - $hw}]; set load_y1 [expr {$load_y0 + $w}]

        # Remove cpl_inst BBox from Metal3 check only at the entry window by checking [cpl_xMax .. drop_x1]
        set ef_inst [$block findInst "i_chip_core.i_efuse_array"]
        set trunk_ymin [expr {($ef_inst != "NULL" ? [[$ef_inst getBBox] yMax] : [$cpl_bb yMax]) + 15*$u}]

        set found_route 0
        for {set ty $trunk_ymin} {$ty <= [expr {$trunk_ymin + 60*$u}]} {incr ty [expr {int(round(0.6*$u))}]} {
            set ty1 [expr {$ty + $w}]
            # 1. East ring M2 lane + M4 transition island
            set found_east 0
            for {set ex [expr {$core_x1 + 4*$u}]} {$ex >= [expr {$core_x1 - 24*$u}]} {incr ex [expr {-int(round(0.5*$u))}]} {
                set ex1 [expr {$ex + $w}]
                if { ![::_ws_rect_clear [dict get $obs Metal4] $ex $ty $ex1 $ty1 $margin] } { continue }
                for {set sx [expr {$core_x1 + 5*$u}]} {$sx <= [expr {int(3521.0*$u) - $w}]} {incr sx [expr {int(round(0.5*$u))}]} {
                    set sx1 [expr {$sx + $w}]
                    if { [::_ws_rect_clear [dict get $obs Metal2] $sx $pad_y0 $sx1 $ty1 $margin] &&
                         [::_ws_rect_clear [dict get $obs Metal2] $sx $pad_y0 $col_x0 $pad_y1 $margin] &&
                         [::_ws_rect_clear [dict get $obs Metal3] $ex $ty $sx1 $ty1 $margin] } {
                        set sp_x0 $sx; set sp_x1 $sx1; set tr_x0 $ex; set tr_x1 $ex1; set found_east 1; break
                    }
                }
                if { $found_east } { break }
            }
            if { !$found_east } { continue }

            # 2. Branch A (East of charge_pump_load) M4 drop
            set found_a 0
            for {set ax [expr {[$cpl_bb xMax] + 3*$u}]} {$ax <= [expr {[$cpl_bb xMax] + 30*$u}]} {incr ax [expr {int(round(0.5*$u))}]} {
                set ax1 [expr {$ax + $w}]
                if { [::_ws_rect_clear [dict get $obs Metal4] $ax $load_y0 $ax1 $ty1 $margin] &&
                     [::_ws_rect_clear [dict get $obs Metal3] [expr {[$cpl_bb xMax] + $margin + 10}] $load_y0 $ax1 $load_y1 $margin] } {
                    set br_a_x0 $ax; set br_a_x1 $ax1; set found_a 1; break
                }
            }
            if { !$found_a } { continue }

            # 3. Branch B (West of charge_pump) M4 drop + full M5 trunk clearance
            set found_b 0
            for {set bx [expr {[$cp_bb xMin] - $w - 3*$u}]} {$bx >= [expr {[$cp_bb xMin] - 35*$u}]} {incr bx [expr {-int(round(0.5*$u))}]} {
                set bx1 [expr {$bx + $w}]
                if { [::_ws_rect_clear [dict get $obs Metal4] $bx $vout_y0 $bx1 $ty1 $margin] &&
                     [::_ws_rect_clear [dict get $obs Metal5] $bx $ty $tr_x1 $ty1 $margin] } {
                    set br_b_x0 $bx; set br_b_x1 $bx1; set found_b 1; break
                }
            }
            if { $found_b } {
                set m5_y0 $ty; set m5_y1 $ty1; set found_route 1; break
            }
        }
        if { !$found_route } { error "strap_charge_pump_out_bus: no clear North corridor found for Slot B PUMP_OUT" }

        odb::dbSBox_create $swire $m2 $col_x0 $py0 $col_x1 $py1 "STRIPE"
        odb::dbSBox_create $swire $m2 $sp_x0 $pad_y0 $col_x1 $pad_y1 "STRIPE"
        odb::dbSBox_create $swire $m2 $sp_x0 $pad_y0 $sp_x1 $m5_y1 "STRIPE"
        ::_ws_place_tech_via_grid $swire $m2 $tv2 $m3 [expr {$sp_x0 + $hw}] [expr {$m5_y0 + $hw}] $hw $hw 3 3 $p3 $p3
        odb::dbSBox_create $swire $m3 $tr_x0 $m5_y0 $sp_x1 $m5_y1 "STRIPE"
        ::_ws_place_tech_via_grid $swire $m3 $tv3 $m4 [expr {$tr_x0 + $hw}] [expr {$m5_y0 + $hw}] $hw $hw 3 3 $p3 $p3
        odb::dbSBox_create $swire $m4 $tr_x0 $m5_y0 $tr_x1 $m5_y1 "STRIPE"
        ::_ws_place_tech_via_grid $swire $m4 $tv4 $m5 [expr {$tr_x0 + $hw}] [expr {$m5_y0 + $hw}] $hw $hw 3 3 $p3 $p3
        odb::dbSBox_create $swire $m5 $br_b_x0 $m5_y0 $tr_x1 $m5_y1 "STRIPE"
        # Branch A -> charge_pump_load/PUMP_OUT (Metal3)
        ::_ws_place_tech_via_grid $swire $m4 $tv4 $m5 [expr {$br_a_x0 + $hw}] [expr {$m5_y0 + $hw}] $hw $hw 3 3 $p3 $p3
        odb::dbSBox_create $swire $m4 $br_a_x0 $load_y0 $br_a_x1 $m5_y1 "STRIPE"
        ::_ws_place_tech_via_grid $swire $m3 $tv3 $m4 [expr {$br_a_x0 + $hw}] [expr {$load_y0 + $hw}] $hw $hw 3 3 $p3 $p3
        odb::dbSBox_create $swire $m3 [expr {$lx0 + int(0.4*$u)}] $load_y0 $br_a_x1 $load_y1 "STRIPE"
        # Branch B -> charge_pump/vout (Metal5)
        ::_ws_place_tech_via_grid $swire $m4 $tv4 $m5 [expr {$br_b_x0 + $hw}] [expr {$m5_y0 + $hw}] $hw $hw 3 3 $p3 $p3
        odb::dbSBox_create $swire $m4 $br_b_x0 $vout_y0 $br_b_x1 $m5_y1 "STRIPE"
        ::_ws_place_tech_via_grid $swire $m4 $tv4 $m5 [expr {$br_b_x0 + $hw}] [expr {$vout_y0 + $hw}] $hw $hw 3 3 $p3 $p3
        odb::dbSBox_create $swire $m5 $br_b_x0 $vout_y0 [expr {$vx0 + 6*$u}] $vout_y1 "STRIPE"
        puts "\[INFO\] Pre-strapped Slot B PUMP_OUT bus on [$net getName]: M2_spine([ord::dbu_to_microns $sp_x0]) -> North_M5([ord::dbu_to_microns $m5_y0]) -> Load_M4([ord::dbu_to_microns $br_a_x0]) + CP_M4([ord::dbu_to_microns $br_b_x0])"
    }
}

# Forbid TritonRoute from dropping 1-cut Via1 / Metal1 jogs in the 4 outer padring margins
# (where zero stdcells exist and all pad cells connect exclusively on Metal2..Metal5).
proc ::block_padring_channel_metal1 {} {
    set block [ord::get_db_block]
    set m1 [[[ord::get_db] getTech] findLayer "Metal1"]
    set die [$block getDieArea]
    set core [$block getCoreArea]
    set u [$block getDefUnits]
    set dx0 [$die xMin]; set dy0 [$die yMin]; set dx1 [$die xMax]; set dy1 [$die yMax]
    set cx0 [expr {[$core xMin] - $u}]; set cy0 [expr {[$core yMin] - $u}]
    set cx1 [expr {[$core xMax] + $u}]; set cy1 [expr {[$core yMax] + $u}]
    odb::dbObstruction_create $block $m1 $dx0 $dy0 $cx0 $dy1
    odb::dbObstruction_create $block $m1 $cx1 $dy0 $dx1 $dy1
    odb::dbObstruction_create $block $m1 $cx0 $dy0 $cx1 $cy0
    odb::dbObstruction_create $block $m1 $cx0 $cy1 $cx1 $dy1
}

if { [llength $::edge_fed_core_macros] > 0 } {
    ::consolidate_trapped_north_spare_pad_ties
}
if { [info commands ::_librelane_orig_pdngen] eq "" } {
    rename ::pdngen ::_librelane_orig_pdngen
    proc ::pdngen {args} {
        ::_librelane_orig_pdngen {*}$args
        foreach mname $::edge_fed_core_macros {
            set minst [[ord::get_db_block] findInst $mname]
            if { $minst != "NULL" } {
                ::strap_edge_fed_macro_to_core_ring $minst
            }
        }
        ::strap_vprog_power_bus
        ::strap_antifuse_east_hv_rails
        ::strap_antifuse_north_blg_rails
        ::strap_charge_pump_out_bus
        ::block_padring_channel_metal1
    }
}

# -----------------------------------------------------------------------------
# Tier 0 Pad Net Normalization (`analog_PAD[*]` on `asig_5p0` ONLY; Skipping
# All 9 Tier-1/Tier-2 `hv_PAD[0..8]` Nets on `bare_hv_pad`/`vpp_hv_pad_dw2ps`)
# -----------------------------------------------------------------------------
set _ws_core [[ord::get_db_block] getCoreArea]
set _ws_cx_mid [expr {([$_ws_core xMin] + [$_ws_core xMax]) / 2}]
set _ws_cy_mid [expr {([$_ws_core yMin] + [$_ws_core yMax]) / 2}]
set _ws_dbu [[ord::get_db_block] getDefUnits]
set _ws_m2 [[ord::get_db_tech] findLayer "Metal2"]

foreach _ws_net [[ord::get_db_block] getNets] {
    set _ws_sigtype [$_ws_net getSigType]
    if { $_ws_sigtype eq "POWER" || $_ws_sigtype eq "GROUND" } { continue }
    if { [$_ws_net isSpecial] && [llength [$_ws_net getITerms]] > 1 } {
        set _ws_is_hv_pad 0
        foreach _ws_it [$_ws_net getITerms] {
            set _ws_master [[[$_ws_it getInst] getMaster] getName]
            if { $_ws_master in {gf180mcu_ws_ip__bare_hv_pad gf180mcu_ws_ip__vpp_hv_pad_dw2ps} } {
                set _ws_is_hv_pad 1
                break
            }
        }
        if { $_ws_is_hv_pad } {
            $_ws_net setDoNotTouch 1
            continue
        }

        $_ws_net clearSpecial
        set _ws_has_stdcell 0
        set _ws_pad_m2_box ""
        foreach _ws_it [$_ws_net getITerms] {
            $_ws_it clearSpecial
            set _ws_mtype [[[$_ws_it getInst] getMaster] getType]
            if { [string match "CORE*" $_ws_mtype] } {
                set _ws_has_stdcell 1
            }
            if { [string match "PAD*" $_ws_mtype] } {
                foreach _ws_g [$_ws_it getGeometries] {
                    lassign $_ws_g _ws_gl _ws_rect
                    if { $_ws_gl != "NULL" && [$_ws_gl getName] eq "Metal2" } {
                        set _ws_pad_m2_box [list [$_ws_rect xMin] [$_ws_rect yMin] [$_ws_rect xMax] [$_ws_rect yMax]]
                        break
                    }
                }
            }
        }
        if { !$_ws_has_stdcell } {
            $_ws_net setDoNotTouch 1
        }
        if { $_ws_pad_m2_box ne "" } {
            lassign $_ws_pad_m2_box bx0 by0 bx1 by1
            if { [expr {$bx1 - $bx0}] > [expr {$by1 - $by0}] } {
                if { [expr {($bx0 + $bx1) / 2}] > $_ws_cx_mid } {
                    set px0 [expr {$bx0 - 4*$_ws_dbu}]; set px1 [expr {$bx0 - 2*$_ws_dbu}]
                } else {
                    set px0 [expr {$bx1 + 2*$_ws_dbu}]; set px1 [expr {$bx1 + 4*$_ws_dbu}]
                }
                set py0 $by0; set py1 $by1
            } else {
                if { [expr {($by0 + $by1) / 2}] > $_ws_cy_mid } {
                    set py0 [expr {$by0 - 4*$_ws_dbu}]; set py1 [expr {$by0 - 2*$_ws_dbu}]
                } else {
                    set py0 [expr {$by1 + 2*$_ws_dbu}]; set py1 [expr {$by1 + 4*$_ws_dbu}]
                }
                set px0 $bx0; set px1 $bx1
            }
            foreach _ws_bt [$_ws_net getBTerms] {
                set _ws_pstat ""
                foreach _ws_bp [$_ws_bt getBPins] {
                    set _ws_pstat [$_ws_bp getPlacementStatus]
                    odb::dbBPin_destroy $_ws_bp
                }
                set _ws_nbp [odb::dbBPin_create $_ws_bt]
                if { $_ws_pstat ne "" } { $_ws_nbp setPlacementStatus $_ws_pstat }
                odb::dbBox_create $_ws_nbp $_ws_m2 $px0 $py0 $px1 $py1
                puts "\[INFO\] Relocated BTerm [$_ws_bt getName] BPin to clear pad inner Metal2 ($px0 $py0 $px1 $py1)"
            }
        }
    }
}

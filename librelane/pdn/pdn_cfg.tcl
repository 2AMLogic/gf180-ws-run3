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
        #append_if_equals arg_list PDN_EXTEND_TO "boundary" -extend_to_boundary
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

        #if { [info exists ::env(PDN_CORE_VERTICAL_LAYER)] } {
        #    add_pdn_connect \
        #        -grid stdcell_grid \
        #        -layers "$::env(PDN_CORE_VERTICAL_LAYER) $::env(PDN_HORIZONTAL_LAYER)"
        #}

        #if { [info exists ::env(PDN_CORE_HORIZONTAL_LAYER)] } {
        #    add_pdn_connect \
        #        -grid stdcell_grid \
        #        -layers "$::env(PDN_CORE_HORIZONTAL_LAYER) $::env(PDN_VERTICAL_LAYER)"
        #}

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

# Strap full-width edge-fed macros (e.g. cryo_char_block: West/East Metal4 VDD tabs + Metal5 VSS
# ring segments) directly onto the West/East Metal4 Core Rings immediately after pdngen builds them.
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

if { [llength $::edge_fed_core_macros] > 0 } {
    ::consolidate_trapped_north_spare_pad_ties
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
        }
    }
}

# OpenROAD PadRing `place_io_terminals` marks every pad BTerm net SPECIAL and places the
# top-level BTerm BPin on the outer Metal5 bondpad (~384 um outside CORE_AREA). For 1-terminal
# pass-through analog/HV pads (`asig_5p0/ASIG5V`, `bare_hv_pad/PAD`, `vpp_hv_pad_dw2ps/PAD`)
# that connect into core macros, clear SPECIAL, mark DoNotTouch (so RepairDesign/Resizer never
# insert CMOS buffers onto analog/16V HV nets), and relocate the BTerm BPin to straddle the
# core-facing edge of the pad's inner Metal2 finger (+/- 1 um) so GlobalRouting, DetailedRouting,
# and OpenRCX WireNormalizer (`!recti.contains(rectb)`, avoiding ODB-0420) all succeed cleanly.
set _ws_core [[ord::get_db_block] getCoreArea]
set _ws_cx_mid [expr {([$_ws_core xMin] + [$_ws_core xMax]) / 2}]
set _ws_cy_mid [expr {([$_ws_core yMin] + [$_ws_core yMax]) / 2}]
set _ws_dbu [[ord::get_db_block] getDefUnits]
set _ws_m2 [[ord::get_db_tech] findLayer "Metal2"]

foreach _ws_net [[ord::get_db_block] getNets] {
    set _ws_sigtype [$_ws_net getSigType]
    if { $_ws_sigtype eq "POWER" || $_ws_sigtype eq "GROUND" } { continue }
    if { [$_ws_net isSpecial] && [llength [$_ws_net getITerms]] > 1 } {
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
                puts "\[INFO\] Relocated BTerm [$_ws_bt getName] BPin to straddle pad inner Metal2 ($px0 $py0 $px1 $py1)"
            }
        }
    }
}

# -----------------------------------------------------------------------------
# V4.2b-Safe Wide-Wire + 16-Cut-Via Non-Default Routing (NDR) Hook for HV,
# Analog Supply, Blow-Return, and 4-Wire Kelvin Pass-Through Nets
# -----------------------------------------------------------------------------
# Empirically verified on OpenROAD 26Q4 (`write_db`/`read_db`, `RepairDesign`,
# `GlobalRouting`, `DetailedRouting` = 0 DRC, `OpenROAD.RCX` = 0 ODB-0391/0420)
# and Foundry KLayout `gf180mcu.drc` (`V1..V4.2b = 0`, `V1..V4.3b = 0`,
# `M2..M4.2a = 0`, `MT.2a = 0`):
#   1. Uses built-in TechLEF `Via{1..4}_4X4H_{HV,VH,HH,VV}_DEFAULT` masters
#      (16 parallel cuts at 0.360 um cut-to-cut spacing with 0.010/0.060 um
#      4-side metal enclosure -> 0.28 ohm & 16 mA EM capacity per transition,
#      avoiding both `VIARULE GENERATE` 0.26 um `V4.2b` errors AND TechLEF
#      `Via{2,3}_2X2_0_60_10_60_*` 0.000 um-enclosure `V2.3b`/`V3.3b` errors).
#   2. `Metal2 = 2.24 um` (< 2.54 um pad inner Metal2 finger & relocated BTerm
#      BPin) + `2.0..4.0 um` core-facing BPin offset prevents both OpenRCX
#      `ODB-0420` (`!recti.contains(rectb)`) and `ODB-0391` (wide wire end-cap
#      touching BTerm and pad ITerm at a single wire point).
#   3. `Metal3 = 2.24 um` (<= 2.56 um clear vertical window between 3.92 um
#      row-pitch `M1->M4` stacked PDN via pillars).
#   4. Spacing `{0.40 0.40 0.28 0.28 0.90}` guarantees Euclidean diagonal
#      corner clearance (`M2.2a = 0`, `MT.2a = 0`) while clearing 0.28 um-spaced
#      macro `Metal4` pin obstructions (`DRT = 0`).

set _ws_ndr_vias_4x4h_all [list \
    Via1_4X4H_HV_DEFAULT Via1_4X4H_VH_DEFAULT Via1_4X4H_HH_DEFAULT Via1_4X4H_VV_DEFAULT \
    Via2_4X4H_VH_DEFAULT Via2_4X4H_HV_DEFAULT Via2_4X4H_HH_DEFAULT Via2_4X4H_VV_DEFAULT \
    Via3_4X4H_HV_DEFAULT Via3_4X4H_VH_DEFAULT Via3_4X4H_HH_DEFAULT Via3_4X4H_VV_DEFAULT \
    Via4_4X4H_VH_DEFAULT Via4_4X4H_HV_DEFAULT Via4_4X4H_HH_DEFAULT Via4_4X4H_VV_DEFAULT \
]

if { [[ord::get_db_block] findNonDefaultRule "WS_NDR_HV_POWER"] == "NULL" } {
    create_ndr -name WS_NDR_HV_POWER \
        -width   {Metal1 2.24 Metal2 2.24 Metal3 2.24 Metal4 3.36 Metal5 5.40} \
        -spacing {Metal1 0.40 Metal2 0.40 Metal3 0.28 Metal4 0.28 Metal5 0.90} \
        -via     $_ws_ndr_vias_4x4h_all
}

if { [[ord::get_db_block] findNonDefaultRule "WS_NDR_HV_ANALOG"] == "NULL" } {
    create_ndr -name WS_NDR_HV_ANALOG \
        -width   {Metal1 2.24 Metal2 2.24 Metal3 2.24 Metal4 2.24 Metal5 2.70} \
        -spacing {Metal1 0.40 Metal2 0.40 Metal3 0.28 Metal4 0.28 Metal5 0.90} \
        -via     $_ws_ndr_vias_4x4h_all
}

foreach _ws_net [[ord::get_db_block] getNets] {
    set _ws_sigtype [$_ws_net getSigType]
    if { $_ws_sigtype eq "POWER" || $_ws_sigtype eq "GROUND" } { continue }
    if { ![ $_ws_net isDoNotTouch ] } { continue }

    set _ws_ndr_target ""
    foreach _ws_it [$_ws_net getITerms] {
        set _ws_master [[[$_ws_it getInst] getMaster] getName]
        set _ws_mterm  [[$_ws_it getMTerm] getName]
        if { ($_ws_master eq "efuse_otp_array" && $_ws_mterm eq "VPROG") ||
             ($_ws_master eq "charge_pump_5v_compact_macro" && $_ws_mterm eq "vout") ||
             ($_ws_master eq "charge_pump_load_macro" && $_ws_mterm eq "PUMP_OUT") } {
            set _ws_ndr_target "WS_NDR_HV_POWER"
            break
        } elseif { $_ws_master in {antifuse_macro cryo_char_block yield_mismatch_char_block} } {
            if { $_ws_ndr_target eq "" } {
                set _ws_ndr_target "WS_NDR_HV_ANALOG"
            }
        }
    }
    if { $_ws_ndr_target ne "" } {
        assign_ndr -ndr $_ws_ndr_target -net [$_ws_net getName]
        puts "\[INFO\] Assigned NDR $_ws_ndr_target to net [$_ws_net getName]"
    }
}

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

set has_core_macros 0
set core_area [[ord::get_db_block] getCoreArea]
foreach inst [[ord::get_db_block] getInsts] {
    if { [[$inst getMaster] getType] == "BLOCK" } {
        set box [$inst getBBox]
        if { [$box xMax] > [$core_area xMin] && [$box xMin] < [$core_area xMax] &&
             [$box yMax] > [$core_area yMin] && [$box yMin] < [$core_area yMax] } {
            set has_core_macros 1
            break
        }
    }
}

if { $has_core_macros } {
    define_pdn_grid \
        -macro \
        -default \
        -name macro \
        -starts_with POWER \
        -halo "$::env(PDN_HORIZONTAL_HALO) $::env(PDN_VERTICAL_HALO)"

    add_pdn_connect \
        -grid macro \
        -layers "$::env(PDN_VERTICAL_LAYER) $::env(PDN_HORIZONTAL_LAYER)"

    if { [[ord::get_db_block] findInst "i_chip_core.i_efuse_array"] != "NULL" } {
        define_pdn_grid \
            -macro \
            -instances i_chip_core.i_efuse_array \
            -name efuse_array_grid \
            -starts_with POWER \
            -halo "0.0 0.0"

        add_pdn_stripe \
            -grid efuse_array_grid \
            -layer Metal5 \
            -width 4.0 \
            -offset 0.65 \
            -pitch 200.0 \
            -number_of_straps 1 \
            -nets VDD

        add_pdn_stripe \
            -grid efuse_array_grid \
            -layer Metal4 \
            -width 4.0 \
            -offset 0.65 \
            -pitch 300.0 \
            -number_of_straps 1 \
            -nets VSS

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
                    set px0 [expr {$bx0 - $_ws_dbu}]; set px1 [expr {$bx0 + $_ws_dbu}]
                } else {
                    set px0 [expr {$bx1 - $_ws_dbu}]; set px1 [expr {$bx1 + $_ws_dbu}]
                }
                set py0 $by0; set py1 $by1
            } else {
                if { [expr {($by0 + $by1) / 2}] > $_ws_cy_mid } {
                    set py0 [expr {$by0 - $_ws_dbu}]; set py1 [expr {$by0 + $_ws_dbu}]
                } else {
                    set py0 [expr {$by1 - $_ws_dbu}]; set py1 [expr {$by1 + $_ws_dbu}]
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

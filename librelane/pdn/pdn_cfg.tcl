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

# OpenROAD PadRing `place_io_terminals` marks every pad BTerm net SPECIAL, which causes
# GlobalRouting/DetailedRouting to skip 1-terminal pass-through analog/HV pad nets
# (`asig_5p0/ASIG5V`, `bare_hv_pad/PAD`, `vpp_hv_pad_dw2ps/PAD`) that also connect to
# internal core macro pins. Clear SPECIAL on any non-PG net with >1 ITerms so OpenROAD
# routes from the pad's inner Metal2 fingers to the core macros and passes LVS.
foreach _ws_net [[ord::get_db_block] getNets] {
    set _ws_sigtype [$_ws_net getSigType]
    if { $_ws_sigtype eq "POWER" || $_ws_sigtype eq "GROUND" } { continue }
    if { [$_ws_net isSpecial] && [llength [$_ws_net getITerms]] > 1 } {
        puts "\[INFO\] Clearing SPECIAL flag on pass-through pad-to-core net [$_ws_net getName] ([llength [$_ws_net getITerms]] ITerms)"
        $_ws_net clearSpecial
        foreach _ws_it [$_ws_net getITerms] { $_ws_it clearSpecial }
    }
}

# Timing constraints for the standalone freq_counter synthesis and timing run.
# Same conventions as sel_reg.sdc; clk is the 25 MHz die clock and each
# osc_in[i] clocks its own 5-bit Gray counter up to 250 MHz (4.0 ns period).

current_design $::env(DESIGN_NAME)
set_units -time ns

set clock_port $::env(CLOCK_PORT)

create_clock [get_ports $clock_port] -name $clock_port -period $::env(CLOCK_PERIOD)

# Asynchronous oscillator inputs (N_IN = 8 default): each clocks a 5-bit
# registered Gray-code counter directly up to 250 MHz (4.0 ns period).
set osc_period 4.0
set osc_clocks {}
for {set i 0} {$i < 8} {incr i} {
    set cname "osc_in_$i"
    create_clock [get_ports "osc_in\[$i\]"] -name $cname -period $osc_period
    lappend osc_clocks $cname
}

set_clock_groups -asynchronous \
    -group [get_clocks $clock_port] \
    -group [get_clocks osc_in_0] \
    -group [get_clocks osc_in_1] \
    -group [get_clocks osc_in_2] \
    -group [get_clocks osc_in_3] \
    -group [get_clocks osc_in_4] \
    -group [get_clocks osc_in_5] \
    -group [get_clocks osc_in_6] \
    -group [get_clocks osc_in_7]

set input_delay_value [expr $::env(CLOCK_PERIOD) * $::env(IO_DELAY_CONSTRAINT) / 100]
set output_delay_value [expr $::env(CLOCK_PERIOD) * $::env(IO_DELAY_CONSTRAINT) / 100]
puts "\[INFO] Setting output delay to: $output_delay_value"
puts "\[INFO] Setting input delay to: $input_delay_value"

set_max_fanout $::env(MAX_FANOUT_CONSTRAINT) [current_design]
if { [info exists ::env(MAX_TRANSITION_CONSTRAINT)] } {
    set_max_transition $::env(MAX_TRANSITION_CONSTRAINT) [current_design]
}
if { [info exists ::env(MAX_CAPACITANCE_CONSTRAINT)] } {
    set_max_capacitance $::env(MAX_CAPACITANCE_CONSTRAINT) [current_design]
}

set clocks [get_clocks $clock_port]
set all_clk_objs [get_clocks [concat $clock_port $osc_clocks]]

# Register-port inputs and reset in the 25 MHz CLK domain
set clk_core_input_ports [get_ports {
    rst_n
    addr[*]
    wdata[*]
    we
}]

set_input_delay -min 0.5 -clock $clocks $clk_core_input_ports
set_input_delay -max $input_delay_value -clock $clocks $clk_core_input_ports

# Readback data and done outputs in the 25 MHz CLK domain
set_output_delay -min 0 -clock $clocks [all_outputs]
set_output_delay -max $output_delay_value -clock $clocks [all_outputs]

# Output load
set cap_load [expr $::env(OUTPUT_CAP_LOAD) / 1000.0]
puts "\[INFO] Setting load to: $cap_load"
set_load $cap_load [all_outputs]

puts "\[INFO] Setting clock uncertainty to: $::env(CLOCK_UNCERTAINTY_CONSTRAINT)"
set_clock_uncertainty $::env(CLOCK_UNCERTAINTY_CONSTRAINT) $all_clk_objs

puts "\[INFO] Setting clock transition to: $::env(CLOCK_TRANSITION_CONSTRAINT)"
set_clock_transition $::env(CLOCK_TRANSITION_CONSTRAINT) $all_clk_objs

puts "\[INFO] Setting timing derate to: $::env(TIME_DERATING_CONSTRAINT)%"
set_timing_derate -early [expr 1-[expr $::env(TIME_DERATING_CONSTRAINT) / 100]]
set_timing_derate -late [expr 1+[expr $::env(TIME_DERATING_CONSTRAINT) / 100]]

if { [info exists ::env(OPENLANE_SDC_IDEAL_CLOCKS)] && $::env(OPENLANE_SDC_IDEAL_CLOCKS) } {
    unset_propagated_clock [all_clocks]
} else {
    set_propagated_clock [all_clocks]
}

# Timing constraints for the standalone sel_reg synthesis and timing run.
# Same conventions as chip_top.sdc; the clock is the 25 MHz die clock.

current_design $::env(DESIGN_NAME)
set_units -time ns

set clock_port $::env(CLOCK_PORT)

create_clock [get_ports $clock_port] -name $clock_port -period $::env(CLOCK_PERIOD)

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

# Inputs. The standalone netlist has no pad cells, so the pads are an input
# delay: rst_n and the serial-bus pads arrive through gf180mcu_fd_io pads whose
# PAD to Y delay is 0.53 ns at least and 3.0 ns at most in the PDK's liberty
# files. The minimum is rounded down here; the maximum fits the template's
# 20 % of the period.
set clk_core_input_ports [get_ports {
    rst_n
    spi_sclk
    spi_mosi
    spi_cs_n
}]

set_input_delay -min 0.5 -clock $clocks $clk_core_input_ports
set_input_delay -max $input_delay_value -clock $clocks $clk_core_input_ports

# The serial-bus pads are asynchronous to the clock: each one ends in a
# two-flop synchronizer, so the input delay only bounds the path from the pad
# to the first synchronizer flop. Everything after that flop is timed against
# the clock like any other register-to-register path.

# Committed outputs and MISO
set_output_delay -min 0 -clock $clocks [all_outputs]
set_output_delay -max $output_delay_value -clock $clocks [all_outputs]

# Output load
set cap_load [expr $::env(OUTPUT_CAP_LOAD) / 1000.0]
puts "\[INFO] Setting load to: $cap_load"
set_load $cap_load [all_outputs]

puts "\[INFO] Setting clock uncertainty to: $::env(CLOCK_UNCERTAINTY_CONSTRAINT)"
set_clock_uncertainty $::env(CLOCK_UNCERTAINTY_CONSTRAINT) $clocks

puts "\[INFO] Setting clock transition to: $::env(CLOCK_TRANSITION_CONSTRAINT)"
set_clock_transition $::env(CLOCK_TRANSITION_CONSTRAINT) $clocks

puts "\[INFO] Setting timing derate to: $::env(TIME_DERATING_CONSTRAINT)%"
set_timing_derate -early [expr 1-[expr $::env(TIME_DERATING_CONSTRAINT) / 100]]
set_timing_derate -late [expr 1+[expr $::env(TIME_DERATING_CONSTRAINT) / 100]]

if { [info exists ::env(OPENLANE_SDC_IDEAL_CLOCKS)] && $::env(OPENLANE_SDC_IDEAL_CLOCKS) } {
    unset_propagated_clock [all_clocks]
} else {
    set_propagated_clock [all_clocks]
}

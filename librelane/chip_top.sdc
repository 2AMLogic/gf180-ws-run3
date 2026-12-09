current_design $::env(DESIGN_NAME)
set_units -time ns

set clock_port __VIRTUAL_CLK__
if { [info exists ::env(CLOCK_PORT)] } {
    set port_count [llength $::env(CLOCK_PORT)]

    if { $port_count == "0" } {
        puts "\[WARNING] No CLOCK_PORT found. A dummy clock will be used."
    } elseif { $port_count != "1" } {
        puts "\[WARNING] Multi-clock files are not currently supported by the base SDC file. Only the first clock will be constrained."
    }

    if { $port_count > "0" } {
        set ::clock_port [lindex $::env(CLOCK_PORT) 0]
    }
}

if { $::env(CLOCK_PORT) == $::env(CLOCK_NET) } {
    set port_args [get_ports $clock_port]
} else {
    set port_args [get_pins [lindex $::env(CLOCK_NET) 0]]
}

puts "\[INFO] Using clock $clock_port…"
create_clock {*}$port_args -name $clock_port -period $::env(CLOCK_PERIOD)

# On-die asynchronous oscillator / pulse clocks feeding freq_counter Gray/Johnson channels
# and external asynchronous Mode-0 SPI clock (`bidir_PAD[2]` = `SPI_SCLK`, <= 10 MHz):
set async_clk_groups [list -group [get_clocks $clock_port]]

set spi_sclk_port [get_ports -quiet {bidir_PAD[2]}]
if { [llength $spi_sclk_port] == 1 } {
    puts "\[INFO] Defining asynchronous external SPI clock spi_sclk_clk…"
    create_clock $spi_sclk_port -name spi_sclk_clk -period 100.0
    lappend async_clk_groups -group [get_clocks spi_sclk_clk]
}

# Match exact root nets (without leading `*` wildcard so post-CTS `clknet_*` buffer nets do not match)
set cbcm_phi1_drv [get_pins -quiet -of_objects [get_nets -quiet {i_chip_core.cbcm_phi1 i_chip_core/cbcm_phi1}] -filter "direction == output"]
if { [llength $cbcm_phi1_drv] == 1 } {
    puts "\[INFO] Defining on-die oscillator clock cbcm_phi1_clk…"
    create_clock $cbcm_phi1_drv -name cbcm_phi1_clk -period 40.0
    lappend async_clk_groups -group [get_clocks cbcm_phi1_clk]
}

set cryo_ro_drv [get_pins -quiet {i_chip_core.i_cryo_char/RO_OUT i_chip_core/i_cryo_char/RO_OUT *i_cryo_char/RO_OUT}]
if { [llength $cryo_ro_drv] == 1 } {
    puts "\[INFO] Defining on-die oscillator clock cryo_ro_div_clk…"
    create_clock $cryo_ro_drv -name cryo_ro_div_clk -period 100.0
    lappend async_clk_groups -group [get_clocks cryo_ro_div_clk]
}

set rf_ro3_drv [get_pins -quiet *i_rf_ant_buf_ro3v3/Z]
if { [llength $rf_ro3_drv] != 1 } {
    set rf_ro3_drv [get_pins -quiet {i_chip_core.i_rf_char/ro3v3_out i_chip_core/i_rf_char/ro3v3_out *i_rf_char/ro3v3_out}]
}
if { [llength $rf_ro3_drv] == 1 } {
    puts "\[INFO] Defining on-die oscillator clock rf_ro3v3_clk…"
    create_clock $rf_ro3_drv -name rf_ro3v3_clk -period 15.0
    lappend async_clk_groups -group [get_clocks rf_ro3v3_clk]
}

set rf_ro6_drv [get_pins -quiet *i_rf_ant_buf_ro6v0/Z]
if { [llength $rf_ro6_drv] != 1 } {
    set rf_ro6_drv [get_pins -quiet {i_chip_core.i_rf_char/ro6v0_out i_chip_core/i_rf_char/ro6v0_out *i_rf_char/ro6v0_out}]
}
if { [llength $rf_ro6_drv] == 1 } {
    puts "\[INFO] Defining on-die oscillator clock rf_ro6v0_clk…"
    create_clock $rf_ro6_drv -name rf_ro6v0_clk -period 15.0
    lappend async_clk_groups -group [get_clocks rf_ro6v0_clk]
}

set rf_osc_drv [get_pins -quiet *i_rf_ant_buf_rf_osc/Z]
if { [llength $rf_osc_drv] != 1 } {
    set rf_osc_drv [get_pins -quiet {i_chip_core.i_rf_char/rf_osc_out i_chip_core/i_rf_char/rf_osc_out *i_rf_char/rf_osc_out}]
}
if { [llength $rf_osc_drv] == 1 } {
    puts "\[INFO] Defining on-die oscillator clock rf_osc_clk…"
    create_clock $rf_osc_drv -name rf_osc_clk -period 15.0
    lappend async_clk_groups -group [get_clocks rf_osc_clk]
}

set adc_fout_drv [get_pins -quiet -of_objects [get_nets -quiet {i_chip_core.adc_fout i_chip_core/adc_fout}] -filter "direction == output"]
if { [llength $adc_fout_drv] == 1 } {
    puts "\[INFO] Defining on-die converter pulse clock adc_fout_clk…"
    create_clock $adc_fout_drv -name adc_fout_clk -period 40.0
    lappend async_clk_groups -group [get_clocks adc_fout_clk]
}

set trng_r1_drv [get_pins -quiet *i_trng_entropy_macro/ring1_osc_o]
if { [llength $trng_r1_drv] == 1 } {
    puts "\[INFO] Defining on-die oscillator clock trng_ring1_clk…"
    create_clock $trng_r1_drv -name trng_ring1_clk -period 15.0
    lappend async_clk_groups -group [get_clocks trng_ring1_clk]
}

set trng_r2_drv [get_pins -quiet *i_trng_entropy_macro/ring2_osc_o]
if { [llength $trng_r2_drv] == 1 } {
    puts "\[INFO] Defining on-die oscillator clock trng_ring2_clk…"
    create_clock $trng_r2_drv -name trng_ring2_clk -period 15.0
    lappend async_clk_groups -group [get_clocks trng_ring2_clk]
}

if { [llength $async_clk_groups] > 2 } {
    set_clock_groups -asynchronous {*}$async_clk_groups
}

# `current_adc_ctrl` already gates `r2_pulse = clk & r2_gate_neg_q` via an explicit
# `negedge clk` glitch-free register (`r2_gate_neg_q`, DR-0005), while `range_r2`
# is quasi-static (updated only in `ST_IDLE`, 203 cycles before `r2_gate_neg_q` rises).
# Disable OpenSTA's inferred single-cycle active-high clock-gating check on the
# combinational `adc_comp_clk`/`adc_fout` pulse mux while keeping all register-to-register
# FSM & `r2_active_q -> r2_gate_neg_q` half-cycle paths strictly timed.
set adc_pulse_drvs [get_pins -quiet -of_objects [get_nets -quiet {i_chip_core.adc_comp_clk i_chip_core/adc_comp_clk i_chip_core.adc_fout i_chip_core/adc_fout}] -filter "direction == output"]
if { [llength $adc_pulse_drvs] > 0 } {
    set adc_cg_cells [get_fanin -to $adc_pulse_drvs -only_cells]
    if { [llength $adc_cg_cells] > 0 } {
        set_disable_clock_gating_check $adc_cg_cells
    }
}

# Asynchronous analog comparator outputs feed explicit 2-FF `ASYNC_REG` metastability
# synchronizers (`comp_meta_q` / `comp_out_meta_q`) inside `current_adc_ctrl` & `current_adc_aux_regs`.
set adc_comp_async [get_pins -quiet {i_chip_core.i_current_adc_macro/comp_out i_chip_core.i_current_adc_macro/comp_outb i_chip_core/i_current_adc_macro/comp_out i_chip_core/i_current_adc_macro/comp_outb *i_current_adc_macro/comp_out *i_current_adc_macro/comp_outb}]
if { [llength $adc_comp_async] > 0 } {
    set_false_path -through $adc_comp_async
}

# `trng_entropy_macro` contains an internal 2-FF `sample_clk` (`DR-0014`) synchronizer,
# and `trng_nist_ctrl` asserts `sample_clk` rising edge >= 1 full 25 MHz `clk` cycle
# ahead of `sample_en` sampling `raw_bit`. Constrain `sample_clk` as a /2 generated
# clock from `clk_PAD` so `sample_clk -> raw_bit -> trng_nist_ctrl` is strictly timed!
set trng_sclk_pins [get_pins -quiet *i_trng_entropy_macro/sample_clk]
if { [llength $trng_sclk_pins] == 1 } {
    puts "\[INFO] Defining generated sampler clock trng_sample_clk…"
    create_generated_clock -name trng_sample_clk -source [lindex $port_args 0] -divide_by 2 $trng_sclk_pins
}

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

# Bidirectional pads:
# - `bidir_PAD[0]` (`RO_OUT`) forwards asynchronous ring oscillators to an external SMA scope port.
# - `bidir_PAD[2]` (`SPI_SCLK`) is the `spi_sclk_clk` clock port; `bidir_PAD[3]` (`SPI_MOSI`) and
#   `bidir_PAD[9:5]` (`CS_N_*`) are Mode-0 SPI inputs synchronous to `spi_sclk_clk` (oversampled by
#   2-FF/3-FF `ASYNC_REG` synchronizers in the 25 MHz `clk_PAD` domain).
# - `bidir_PAD[1]` (`READY`), `bidir_PAD[4]` (`SPI_MISO`), and `bidir_PAD[10]` (`BUSY_AF`) are
#   core-clocked digital status/MISO outputs; `bidir_PAD[12:11]` are unused tied-off spare pads.
set sync_status_outputs [get_ports -quiet {bidir_PAD[1] bidir_PAD[4] bidir_PAD[10]}]
if { [llength $sync_status_outputs] > 0 } {
    set_output_delay $output_delay_value -clock $clocks $sync_status_outputs
}

if { [llength [get_clocks -quiet spi_sclk_clk]] == 1 } {
    set spi_sync_inputs [get_ports -quiet {bidir_PAD[3] bidir_PAD[5] bidir_PAD[6] bidir_PAD[7] bidir_PAD[8] bidir_PAD[9]}]
    if { [llength $spi_sync_inputs] > 0 } {
        set_input_delay -min 0 -clock [get_clocks spi_sclk_clk] $spi_sync_inputs
        set_input_delay -max 20.0 -clock [get_clocks spi_sclk_clk] $spi_sync_inputs
    }
}

set ro_out_port [get_ports -quiet {bidir_PAD[0]}]
if { [llength $ro_out_port] > 0 } {
    set_false_path -from $ro_out_port
    set_false_path -to $ro_out_port
}

set spare_bidir_ports [get_ports -quiet {bidir_PAD[11] bidir_PAD[12]}]
if { [llength $spare_bidir_ports] > 0 } {
    set_false_path -from $spare_bidir_ports
    set_false_path -to $spare_bidir_ports
}

# Input-only pads:
# - `rst_n_PAD` is an external asynchronous active-low reset feeding a 2-FF reset synchronizer.
# - `input_PAD[*]` are unused tied-off West spare input pads.
set async_input_ports [get_ports -quiet {rst_n_PAD input_PAD[*]}]
if { [llength $async_input_ports] > 0 } {
    set_false_path -from $async_input_ports
}

# Output load
set cap_load [expr $::env(OUTPUT_CAP_LOAD) / 1000.0]
puts "\[INFO] Setting load to: $cap_load"
set_load $cap_load [all_outputs]

puts "\[INFO] Setting clock uncertainty to: $::env(CLOCK_UNCERTAINTY_CONSTRAINT)"
set_clock_uncertainty $::env(CLOCK_UNCERTAINTY_CONSTRAINT) [all_clocks]

puts "\[INFO] Setting clock transition to: $::env(CLOCK_TRANSITION_CONSTRAINT)"
set_clock_transition $::env(CLOCK_TRANSITION_CONSTRAINT) [all_clocks]

puts "\[INFO] Setting timing derate to: $::env(TIME_DERATING_CONSTRAINT)%"
set_timing_derate -early [expr 1-[expr $::env(TIME_DERATING_CONSTRAINT) / 100]]
set_timing_derate -late [expr 1+[expr $::env(TIME_DERATING_CONSTRAINT) / 100]]

if { [info exists ::env(OPENLANE_SDC_IDEAL_CLOCKS)] && $::env(OPENLANE_SDC_IDEAL_CLOCKS) } {
    unset_propagated_clock [all_clocks]
} else {
    set_propagated_clock [all_clocks]
}

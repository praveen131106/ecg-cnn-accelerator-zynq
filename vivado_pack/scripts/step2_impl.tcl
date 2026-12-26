# step2_impl.tcl - implementation (opt, place, route) + reports.
# Needs build/post_synth.dcp from step1_synth.tcl.
# Writes: build/post_route.dcp, reports/impl_*.rpt, reports/impl_summary.txt

set pack  [file normalize [file join [file dirname [info script]] ..]]
set build [file join $pack build]
set rpt   [file join $pack reports]
file mkdir $rpt

open_checkpoint [file join $build post_synth.dcp]
opt_design
place_design
phys_opt_design
route_design
write_checkpoint -force [file join $build post_route.dcp]

report_timing_summary -max_paths 20 -report_unconstrained -file [file join $rpt impl_timing_summary.rpt]
report_utilization                  -file [file join $rpt impl_utilization.rpt]
report_utilization -hierarchical    -file [file join $rpt impl_utilization_hier.rpt]
report_power                        -file [file join $rpt impl_power.rpt]
report_clock_utilization            -file [file join $rpt impl_clock_utilization.rpt]
report_drc                          -file [file join $rpt impl_drc.rpt]
report_route_status                 -file [file join $rpt impl_route_status.rpt]

# ---- one-line numbers for RESULTS.md (the .rpt files are authoritative)
set wns [get_property SLACK [get_timing_paths -max_paths 1 -nworst 1 -setup]]
set whs [get_property SLACK [get_timing_paths -max_paths 1 -nworst 1 -hold]]
set n_dsp  [llength [get_cells -hier -filter {REF_NAME =~ DSP48*}]]
set n_b36  [llength [get_cells -hier -filter {REF_NAME =~ RAMB36*}]]
set n_b18  [llength [get_cells -hier -filter {REF_NAME =~ RAMB18*}]]
set n_lut  [llength [get_cells -hier -filter {PRIMITIVE_GROUP == LUT}]]
set n_ff   [llength [get_cells -hier -filter {PRIMITIVE_GROUP == FLOP_LATCH}]]
set fo [open [file join $rpt impl_summary.txt] w]
puts $fo "post-route summary (Vivado; the .rpt files are authoritative)"
puts $fo "  WNS (setup) = $wns ns    WHS (hold) = $whs ns    -> timing [expr {($wns >= 0 && $whs >= 0) ? {MET} : {NOT MET}}]"
puts $fo "  DSP48 cells: $n_dsp   RAMB36: $n_b36   RAMB18: $n_b18   LUT cells: $n_lut   FF cells: $n_ff"
puts $fo "  power: see impl_power.rpt (Vivado ESTIMATE, not a measurement)"
close $fo
puts "INFO: WNS=$wns WHS=$whs DSP=$n_dsp RAMB36=$n_b36 RAMB18=$n_b18 LUT=$n_lut FF=$n_ff"
if {$wns < 0 || $whs < 0} {
    puts "ERROR: TIMING NOT MET (WNS=$wns WHS=$whs). Set CLOCK_PERIOD to 15.0 or 20.0 in step1_synth.tcl and rerun all steps."
    puts "       The reports are written. Stopping here, so run_all does not make a bitstream."
    puts "       For timing experiments only: set the environment variable ALLOW_TIMING_FAIL=1 to continue."
    if {![info exists ::env(ALLOW_TIMING_FAIL)] || $::env(ALLOW_TIMING_FAIL) ne "1"} { exit 1 }
}
puts "STEP 2 DONE: implementation OK. Next: step3_bit.tcl"

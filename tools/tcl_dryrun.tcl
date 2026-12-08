# tcl_dryrun.tcl - run the vivado_pack Tcl scripts with every Vivado command replaced by a
# stub that only prints its arguments. Checks Tcl syntax, path handling, the header rewrite,
# the .mem existence checks and the CLOCK_PERIOD arithmetic. It does NOT test Vivado itself.
#   tclsh tools/tcl_dryrun.tcl vivado_pack/scripts/step1_synth.tcl [step2 ...]
foreach cmd {create_project set_property add_files create_ip generate_target synth_design
             write_checkpoint report_utilization report_timing_summary report_power
             report_clock_utilization report_drc report_route_status open_checkpoint
             opt_design place_design phys_opt_design route_design write_bitstream
             write_debug_probes} {
    proc $cmd {args} [list puts_stub $cmd]
}
proc puts_stub {name} {
    upvar args a
    puts "  (stub) $name $a"
}
proc get_ips   {args} { return vio_0 }
proc get_files {args} { return vio_0.xci }
proc current_fileset {args} { return sources_1 }
proc current_project {args} { return ecg_board }
proc current_design {args} { return top_board }
proc get_cells {args} { return [lrepeat 50 fake] }     ;# pretend 50 cells of every kind (FAKE)
proc get_timing_paths {args} { return path0 }
proc get_property {name obj} { if {$name eq "SLACK"} { return 0.123 }; return "" }
set rc 0
# step1's log check needs a log; create a clean stand-in only if none exists (deleted at the end)
set made_logs {}
foreach s $argv {
    set lg [file normalize [file join [file dirname $s] .. logs]]
    if {![file exists $lg]} {
        file mkdir $lg
        set fo [open [file join $lg vivado_step1_synth.log] w]; puts $fo "dry run stand-in log"; close $fo
        lappend made_logs $lg
    }
}
foreach s $argv {
    puts "==== dry run: $s"
    if {[catch {source $s} err]} { puts "DRYRUN ERROR in $s: $err"; set rc 1; break }
}
# The stubs return FAKE numbers: never leave their summary files where they could be
# mistaken for Vivado output.
foreach s $argv {
    set pk [file normalize [file join [file dirname $s] ..]]
    file delete -force [file join $pk reports] [file join $pk build]
}
foreach lg $made_logs { file delete -force $lg }
puts [expr {$rc ? "DRYRUN FAILED" : "DRYRUN OK (fake reports/ and build/ deleted)"}]
exit $rc

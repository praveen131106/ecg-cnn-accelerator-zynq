# test_logcheck.tcl - run the log-check proc from vivado_pack/scripts/step1_synth.tcl (copied
# out of that file at run time, so the test uses exactly the shipped code) on real Vivado logs.
#   tclsh tools/test_logcheck.tcl <step1_synth.tcl> <log> [<log> ...]
set fi [open [lindex $argv 0] r]; set src [read $fi]; close $fi
set a [string first "proc count_bad_synth_lines" $src]
set b [string first "\nlassign \[count_bad_synth_lines" $src]
if {$a < 0 || $b < 0} { puts "proc not found"; exit 2 }
eval [string range $src $a $b]
foreach log [lrange $argv 1 end] {
    set fi [open $log r]; set txt [read $fi]; close $fi
    lassign [count_bad_synth_lines $txt] n311 n3848 shown
    set verdict [expr {($n311 > 0 || $n3848 > 0) ? "FAIL" : "PASS"}]
    puts "[file tail $log]: Synth-8-311 warning lines $n311, Synth-8-3848 no-driver lines in rtl/ $n3848 -> log check $verdict"
    foreach ln [lrange $shown 0 1] { puts "    e.g. [string range $ln 0 140]" }
}

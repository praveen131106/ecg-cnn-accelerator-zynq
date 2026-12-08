# step1_synth.tcl - project + VIO IP + synthesis for the ZedBoard demo (rtl/top_board.v).
# Run from anywhere:   vivado -mode batch -source scripts/step1_synth.tcl
# Writes: build/proj/ (Vivado project), build/gen/*.vh, build/post_synth.dcp, reports/synth_*.rpt

# ===================== EDIT HERE IF TIMING FAILS =====================
# Core clock period in ns. Default 15.0 = 66.67 MHz: on the Vivado PC (2026-12-06) timing was MET at
# 15.0 ns (WNS +0.018 ns, WHS +0.048 ns) and FAILED at 10.0 ns / 100 MHz (WNS -2.865 ns).
# If step2 reports WNS < 0, try 20.0 (50 MHz). (Must be a multiple of 0.125, between 2 and 128.)
set CLOCK_PERIOD 15.0
# =====================================================================
set PAR  4
set PART xc7z020clg484-1
set TOP  top_board

set pack  [file normalize [file join [file dirname [info script]] ..]]
set build [file join $pack build]
set rpt   [file join $pack reports]
set gen   [file join $build gen]
file mkdir $build $rpt $gen

# ---- clock divider for the MMCM in top_board.v: VCO = 1000 MHz, so divider = period in ns
set CLK_DIV_X8 [expr {int(round($CLOCK_PERIOD * 8.0))}]
if {abs($CLK_DIV_X8 / 8.0 - $CLOCK_PERIOD) > 1e-6 || $CLK_DIV_X8 < 16 || $CLK_DIV_X8 > 1024} {
    error "CLOCK_PERIOD=$CLOCK_PERIOD is not a multiple of 0.125 ns between 2 and 128"
}
puts "INFO: core clock period $CLOCK_PERIOD ns ([format %.2f [expr {1000.0 / $CLOCK_PERIOD}]] MHz), CLK_DIV_X8=$CLK_DIV_X8, PAR=$PAR"

# ---- static pre-flight (before any Vivado work): Vivado ignores non-constant assignments in
#      `initial` blocks (Synth 8-311). Icarus accepts them, so simulation passes while the ROM is
#      undriven in hardware (this happened once: conv_layer_generic wrom). Allowed in an initial
#      block: $readmemh/$readmemb calls and constant scalar assignments. Same rule as
#      scripts/lint_initial_blocks.py in the repo.
proc strip_v_comments {t} {
    regsub -all {/\*.*?\*/} $t {} t
    regsub -all {//[^\n]*} $t {} t
    return $t
}
proc initial_bodies {t} {
    set res {}
    foreach idx [regexp -all -indices -inline {\minitial\M} $t] {
        set rest [string range $t [expr {[lindex $idx 1] + 1}] end]
        if {[regexp {^\s*begin\M} $rest]} {
            set depth 0; set stop [string length $rest]
            foreach w [regexp -all -indices -inline {\m(begin|end)\M} $rest] {
                set word [string range $rest [lindex $w 0] [lindex $w 1]]
                if {$word eq "begin"} { incr depth } elseif {$word eq "end"} { incr depth -1 }
                if {$word in {begin end} && $depth == 0} { set stop [lindex $w 1]; break }
            }
            lappend res [string range $rest 0 $stop]
        } else {
            lappend res [string range $rest 0 [string first ";" $rest]]
        }
    }
    return $res
}
set preflight_bad {}
foreach f [glob [file join $pack rtl *.v]] {
    set fi [open $f r]; set t [strip_v_comments [read $fi]]; close $fi
    foreach body [initial_bodies $t] {
        foreach stmt [split $body ";"] {
            set st [string trim $stmt]
            if {[regexp {^(begin\s+)?\$readmem[hb]\s*\(} $st]} { continue }
            if {[regexp {\m(for|while|repeat)\s*\(} $st] ||
                [regexp {\w\s*\[[^\]]*\]\s*(\[[^\]]*\]\s*)?<?=([^=]|$)} $st] ||
                [regexp {(^|[^<>=!])=([^=][^;]*)?\w\s*\[} $st]} {
                lappend preflight_bad "[file tail $f]: [string range [regsub -all {\s+} $st { }] 0 89]"
            }
        }
    }
}
if {[llength $preflight_bad] > 0} {
    foreach b $preflight_bad { puts "PREFLIGHT: non-constant statement in an initial block: $b" }
    error "PREFLIGHT FAILED: Vivado would ignore these initial-block statements (Synth 8-311). Use \$readmemh + a synchronous read instead."
}
puts "INFO: preflight OK - initial blocks contain only \$readmem calls / constants"

# ---- include files: turn the pack-relative "mem/x.mem" paths into absolute paths
#      ($readmemh paths must resolve during synthesis, wherever Vivado runs from)
set memdir [file join $pack mem]
foreach vh {net_params.vh demo_params.vh} {
    set fi [open [file join $pack rtl_templates $vh] r]; set txt [read $fi]; close $fi
    set txt [string map [list "\"mem/" "\"$memdir/"] $txt]
    foreach {all p} [regexp -all -inline {"([^"]+\.mem)"} $txt] {
        if {![file exists $p]} { error "memory file not found: $p" }
    }
    set fo [open [file join $gen $vh] w]; puts -nonewline $fo $txt; close $fo
    puts "INFO: wrote [file join $gen $vh]"
}

# ---- project (in build/, recreated every time)
create_project -force ecg_board [file join $build proj] -part $PART
set_property target_language Verilog [current_project]
add_files -norecurse [glob [file join $pack rtl *.v]]
set_property include_dirs [list $gen] [current_fileset]
add_files -fileset constrs_1 -norecurse [file join $pack constraints zedboard_top.xdc]

# ---- VIO core (no version given: Vivado uses the one it has)
create_ip -name vio -vendor xilinx.com -library ip -module_name vio_0
set_property -dict [list \
    CONFIG.C_NUM_PROBE_IN  {8} \
    CONFIG.C_NUM_PROBE_OUT {2} \
    CONFIG.C_PROBE_IN0_WIDTH {16} \
    CONFIG.C_PROBE_IN1_WIDTH {16} \
    CONFIG.C_PROBE_IN2_WIDTH {16} \
    CONFIG.C_PROBE_IN3_WIDTH {48} \
    CONFIG.C_PROBE_IN4_WIDTH {80} \
    CONFIG.C_PROBE_IN5_WIDTH {80} \
    CONFIG.C_PROBE_IN6_WIDTH {8} \
    CONFIG.C_PROBE_IN7_WIDTH {32} \
    CONFIG.C_PROBE_OUT0_WIDTH {1} \
    CONFIG.C_PROBE_OUT1_WIDTH {1} \
] [get_ips vio_0]
# synthesize the VIO together with the design (no separate out-of-context run)
set_property generate_synth_checkpoint false [get_files vio_0.xci]
generate_target all [get_ips vio_0]

# ---- synthesis
synth_design -top $TOP -part $PART -include_dirs [list $gen] \
    -verilog_define BOARD_BUILD=1 \
    -generic CLK_DIV_X8=$CLK_DIV_X8 -generic PAR=$PAR

write_checkpoint -force [file join $build post_synth.dcp]
report_utilization    -file [file join $rpt synth_utilization.rpt]
report_utilization    -hierarchical -file [file join $rpt synth_utilization_hier.rpt]
report_timing_summary -max_paths 10 -file [file join $rpt synth_timing_summary.rpt]

# ---- sanity checks: if a $readmemh file was not read, the weights are all zero, every
#      multiply becomes 0 and Vivado deletes the multipliers and the ROMs. Stop here if so.
set n_dsp  [llength [get_cells -hier -filter {REF_NAME =~ DSP48*}]]
set n_bram [llength [get_cells -hier -filter {REF_NAME =~ RAMB*}]]
set n_lut  [llength [get_cells -hier -filter {PRIMITIVE_GROUP == LUT}]]
set n_ff   [llength [get_cells -hier -filter {PRIMITIVE_GROUP == FLOP_LATCH}]]
set fo [open [file join $rpt synth_summary.txt] w]
puts $fo "post-synthesis cell counts (the .rpt files are authoritative):"
puts $fo "  CLOCK_PERIOD=$CLOCK_PERIOD ns  PAR=$PAR"
puts $fo "  DSP48 cells: $n_dsp   RAMB cells: $n_bram   LUT cells: $n_lut   FF/latch cells: $n_ff"
close $fo
puts "INFO: post-synthesis DSP48=$n_dsp RAMB=$n_bram LUT=$n_lut FF=$n_ff"
# ---- log check: these messages mean part of the design was silently dropped. The log is the
#      one run_all passes with -log (logs/vivado_step1_synth.log); vivado.log as a fallback.
set logf ""
foreach cand [list [file join $pack logs vivado_step1_synth.log] [file join [pwd] vivado.log]] {
    if {[file exists $cand]} { set logf $cand; break }
}
if {$logf eq ""} {
    error "LOG CHECK FAILED: cannot find the synthesis log to check (run through run_all.bat / run_all.sh)"
}
if {[catch {set fi [open $logf r]; set logtxt [read $fi]; close $fi} err]} {
    # the log is open in Vivado itself; if Windows refuses to share it, run_all repeats this
    # check after Vivado exits (and fails there)
    puts "WARNING: could not read $logf now ($err); run_all checks it after this step"
    set logtxt ""
}
# Count only REAL Vivado warning lines (each must START the line), never echoed Tcl source
# ("# ..." lines) or our own error text:
#   - "WARNING: [Synth 8-311] ..."  (non-constant assignment in an initial block ignored)
#   - "WARNING: [Synth 8-3848] ... does not have driver ... [<path>/rtl/<file>.v:<line>]" for
#     our own RTL only. Vivado IP internals (e.g. vio_0's debug port sl_iport0, under
#     build/proj/.../ip/) are not our RTL and are not counted.
proc count_bad_synth_lines {text} {
    set n311 0; set n3848 0; set shown {}
    foreach ln [split $text "\n"] {
        set ln [string trimright $ln "\r"]
        if {[string match {WARNING: \[Synth 8-311\]*} $ln]} {
            incr n311; if {[llength $shown] < 5} { lappend shown $ln }
        } elseif {[string match {WARNING: \[Synth 8-3848\]*} $ln] &&
                  [regexp {[/\\]rtl[/\\][^/\\\]]+\.v:[0-9]+\]} $ln] &&
                  ![regexp {vio_0|sl_iport} $ln]} {
            incr n3848; if {[llength $shown] < 5} { lappend shown $ln }
        }
    }
    return [list $n311 $n3848 $shown]
}
lassign [count_bad_synth_lines $logtxt] n311 n3848 shown
foreach ln $shown { puts "  bad log line: [string range $ln 9 end]" }
if {$n311 > 0 || $n3848 > 0} {
    error "LOG CHECK FAILED: Synth-8-311 warning lines x$n311, Synth-8-3848 no-driver lines in rtl/ x$n3848 in $logf. Part of the design is undriven; do not continue."
}
puts "INFO: log check OK - 0 Synth-8-311 warning lines, 0 Synth-8-3848 no-driver lines in rtl/ ($logf)"
# RAMB >= 30: the fixed design gives 44 RAMB cells after synthesis (Vivado PC, 2026-12-06); the
# broken design with undriven weight ROMs gave 16. DSP48 > 0 is kept as a second guard.
set RAMB_MIN 30
if {$n_dsp == 0 || $n_bram < $RAMB_MIN} {
    error "SANITY CHECK FAILED: DSP48=$n_dsp (need > 0) RAMB=$n_bram (need >= $RAMB_MIN) after synthesis. The weight ROMs are probably missing (weights constant -> logic optimized away). Search the log for 'readmem' and 'Synth 8-311'."
}
set n_latch [llength [get_cells -hier -filter {REF_NAME =~ LD*}]]
if {$n_latch > 0} { puts "WARNING: $n_latch latch cells inferred - check synth_utilization.rpt" }
puts "STEP 1 DONE: synthesis OK. Next: step2_impl.tcl"

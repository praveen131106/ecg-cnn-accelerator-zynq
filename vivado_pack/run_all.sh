#!/usr/bin/env bash
# run_all.sh - build the ZedBoard bitstream: synth -> impl -> bitstream, one step at a time.
# Usage:  source /tools/Xilinx/Vivado/<version>/settings64.sh   (if vivado is not on PATH)
#         bash run_all.sh
# Stops at the first step that fails. Logs: logs/vivado_step*.log
set -u
cd "$(dirname "$0")"
command -v vivado >/dev/null || { echo "ERROR: vivado not on PATH (source settings64.sh first)"; exit 1; }
mkdir -p logs
for s in step1_synth step2_impl step3_bit; do
    echo; echo "===== $s  started $(date) ====="
    if ! vivado -mode batch -nojournal -log "logs/vivado_$s.log" -source "scripts/$s.tcl"; then
        echo; echo "===== FAILED at $s - see logs/vivado_$s.log ====="
        exit 1
    fi
    if [ "$s" = step1_synth ] && [ ! -f logs/vivado_step1_synth.log ]; then
        echo "===== FAILED: log check - logs/vivado_step1_synth.log not found ====="; exit 1
    fi
    # real warning lines only (line START); 8-3848 only when it points into rtl/ (not Vivado IP such as vio_0)
    if [ "$s" = step1_synth ]; then
        n311=$(grep -c '^WARNING: \[Synth 8-311\]' logs/vivado_step1_synth.log)
        n3848=$(grep '^WARNING: \[Synth 8-3848\]' logs/vivado_step1_synth.log | grep -E '[/\\]rtl[/\\]' | grep -v -e vio_0 -e sl_iport | wc -l)
        if [ "$n311" -gt 0 ] || [ "$n3848" -gt 0 ]; then
            echo "===== FAILED: log check - Synth-8-311 lines: $n311, Synth-8-3848 no-driver lines in rtl/: $n3848 (logs/vivado_step1_synth.log) ====="
            exit 1
        fi
    fi
    echo "===== $s  finished $(date) ====="
done
echo; echo "ALL STEPS DONE. Bitstream: build/top_board.bit   Probes: build/top_board.ltx"
echo "Check reports/impl_summary.txt (WNS must be >= 0) before using the bitstream."

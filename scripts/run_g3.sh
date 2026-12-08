#!/usr/bin/env bash
# run_g3.sh - G3 whole-network RTL simulation in resumable chunks.
# The 2,000 subset rows are split into 16 chunks of 125 rows. A chunk whose log already
# ends in PASS/FAIL is skipped, so the run can be resumed after an interruption.
#   bash scripts/run_g3.sh [PAR] [max_chunks_this_call]      (default PAR=4, all chunks)
# Runs 4 chunks in parallel. Then: .venv/bin/python scripts/g3_report.py
set -u
cd "$(dirname "$0")/.."
PAR=${1:-4}
MAX=${2:-16}
CH=125
OUT=results/g3/par$PAR
mkdir -p "$OUT" build
todo=()
for c in $(seq 0 15); do
    if ! grep -qE "PASS|FAIL" "$OUT/chunk$c.log" 2>/dev/null; then todo+=("$c"); fi
done
todo=("${todo[@]:0:$MAX}")
echo "PAR=$PAR: chunks to run now: ${todo[*]:-none}"
run_chunk() {
    local c=$1 r0=$(( $1 * CH ))
    iverilog -g2005 -I rtl -o "build/tb_network_p${PAR}_c$c.vvp" \
        -Ptb_network.PAR=$PAR -Ptb_network.ROW0=$r0 -Ptb_network.NB=$CH \
        -Ptb_network.OUTFILE=\"$OUT/rtl_out_c$c.txt\" \
        rtl/conv_layer_generic.v rtl/dense_layer.v rtl/argmax5.v rtl/network_top.v tb/tb_network.v \
        && vvp -n "build/tb_network_p${PAR}_c$c.vvp" > "$OUT/chunk$c.log" 2>&1
}
i=0
for c in "${todo[@]}"; do
    run_chunk "$c" &
    i=$((i + 1))
    if (( i % 4 == 0 )); then wait; fi
done
wait
grep -h "network PAR" "$OUT"/chunk*.log 2>/dev/null | sort -t' ' -k4 -n

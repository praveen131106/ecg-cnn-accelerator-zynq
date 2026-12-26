#!/usr/bin/env bash
# run_g6_par_sweep.sh - gate G6: same RTL, PAR = 1 2 4 8 16, every logit checked against the golden model.
# Uses Verilator (tested with 5.020) because it is about 40 times faster than Icarus on tb_network.
#   bash scripts/run_g6_par_sweep.sh [beats per setting, default 2000] [output folder, default results/g6]
# Writes one log per setting and summary.csv. Ends with PASS or FAIL.
set -euo pipefail
cd "$(dirname "$0")/.."
NB="${1:-2000}"; OUT="${2:-results/g6}"; BUILD=build/g6
SRC="rtl/conv_layer_generic.v rtl/dense_layer.v rtl/argmax5.v rtl/network_top.v tb/tb_network.v"
mkdir -p "$OUT" "$BUILD"
echo "PAR,beats,logit_mismatches,cycles_per_beat,speedup_vs_PAR1" > "$OUT/summary.csv"
base=""
for P in 1 2 4 8 16; do
    verilator --binary --timing -O3 -Wno-fatal -Wno-lint -Wno-style -Irtl -Iresults/demo \
        --top-module tb_network -GPAR=$P -GROW0=0 -GNB="$NB" "-GOUTFILE=\"$BUILD/rtl_out_par$P.txt\"" \
        --Mdir "$BUILD/par$P" $SRC > "$BUILD/compile_par$P.log" 2>&1
    log="$OUT/par$P.log"
    { echo "command: verilator (PAR=$P NB=$NB) tb/tb_network.v"; verilator --version; "$BUILD/par$P/Vtb_network"; } > "$log"
    line=$(grep '^network PAR=' "$log"); echo "$line"
    case "$line" in *"-> PASS") ;; *) echo "G6 FAIL at PAR=$P"; exit 1;; esac
    cyc=$(sed -E 's/.*cycles\/beat min ([0-9]+) max ([0-9]+).*/\1 \2/' <<< "$line"); set -- $cyc
    [ "$1" = "$2" ] || { echo "G6 FAIL: cycle count changes between beats"; exit 1; }
    mism=$(sed -E 's/.*logit mismatches ([0-9]+).*/\1/' <<< "$line")
    base="${base:-$1}"
    echo "$P,$NB,$mism,$1,$(awk "BEGIN{printf \"%.2f\", $base/$1}")" >> "$OUT/summary.csv"
    cut -d' ' -f1-7 "$BUILD/rtl_out_par$P.txt" | cmp - <(cut -d' ' -f1-7 "$BUILD/rtl_out_par1.txt")
done
echo "G6 PASS: all settings give the same class and logits on $NB beats"

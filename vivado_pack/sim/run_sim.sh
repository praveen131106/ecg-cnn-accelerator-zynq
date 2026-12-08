#!/usr/bin/env bash
# Optional self-check of the pack with Icarus Verilog (5-10 minutes).
set -e
cd "$(dirname "$0")/.."
mkdir -p build
iverilog -g2012 -I rtl_templates -o build/tb_top_board.vvp rtl/conv_layer_generic.v rtl/dense_layer.v rtl/argmax5.v rtl/network_top.v rtl/top_board.v sim/tb_top_board.v
vvp -n build/tb_top_board.vvp

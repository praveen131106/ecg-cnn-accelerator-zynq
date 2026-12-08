@echo off
rem Optional self-check of the pack with Icarus Verilog (5-10 minutes). Run from vivado_pack\.
cd /d "%~dp0.."
if not exist build mkdir build
iverilog -g2012 -I rtl_templates -o build/tb_top_board.vvp rtl/conv_layer_generic.v rtl/dense_layer.v rtl/argmax5.v rtl/network_top.v rtl/top_board.v sim/tb_top_board.v || exit /b 1
vvp -n build/tb_top_board.vvp

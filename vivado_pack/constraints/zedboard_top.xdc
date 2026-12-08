## zedboard_top.xdc - constraints for rtl/top_board.v (ZedBoard, XC7Z020-CLG484-1)
##
## Clock pin Y9 and LED LD0 pin T22 + IO standards are copied from constraints/zedboard_bringup.xdc
## (the blink design that was already taken to a bitstream).
## LD1..LD7 pins are from the Digilent ZedBoard master XDC (LEDs are on bank 33, 3.3 V).
## CHECK LD1..LD7 against the master XDC / ZedBoard schematic before building if you can.

## 100 MHz oscillator (bank 13)
set_property -dict {PACKAGE_PIN Y9 IOSTANDARD LVCMOS33} [get_ports clk]
create_clock -period 10.000 -name sys_clk [get_ports clk]
## The core clock comes from the MMCM inside top_board.v; Vivado derives it automatically
## (period = CLOCK_PERIOD set in scripts/step1_synth.tcl).

## User LEDs LD0..LD7 (bank 33)
set_property -dict {PACKAGE_PIN T22 IOSTANDARD LVCMOS33} [get_ports {led[0]}]
set_property -dict {PACKAGE_PIN T21 IOSTANDARD LVCMOS33} [get_ports {led[1]}]
set_property -dict {PACKAGE_PIN U22 IOSTANDARD LVCMOS33} [get_ports {led[2]}]
set_property -dict {PACKAGE_PIN U21 IOSTANDARD LVCMOS33} [get_ports {led[3]}]
set_property -dict {PACKAGE_PIN V22 IOSTANDARD LVCMOS33} [get_ports {led[4]}]
set_property -dict {PACKAGE_PIN W22 IOSTANDARD LVCMOS33} [get_ports {led[5]}]
set_property -dict {PACKAGE_PIN U19 IOSTANDARD LVCMOS33} [get_ports {led[6]}]
set_property -dict {PACKAGE_PIN U14 IOSTANDARD LVCMOS33} [get_ports {led[7]}]

## LEDs are slow status outputs: no output timing requirement
set_false_path -to [get_ports {led[*]}]

## Configuration bank voltage (removes the CFGBVS DRC warning)
set_property CFGBVS VCCO [current_design]
set_property CONFIG_VOLTAGE 3.3 [current_design]

## zedboard_bringup.xdc
## Week 5, Task A - minimal bring-up constraints.
##
## Only a clock and one LED are mapped on purpose: fewer constraints
## means fewer places for a typo to break your very first build.
## Pin numbers verified against the Digilent ZedBoard master XDC.

## System clock - 100 MHz oscillator, bank 13
set_property -dict {PACKAGE_PIN Y9 IOSTANDARD LVCMOS33} [get_ports clk]
create_clock -period 10.000 -name sys_clk [get_ports clk]

## LED0 (LD0) - bank 33
set_property -dict {PACKAGE_PIN T22 IOSTANDARD LVCMOS33} [get_ports led]

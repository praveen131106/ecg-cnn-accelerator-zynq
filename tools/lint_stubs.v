// lint_stubs.v - EMPTY stand-ins for the Xilinx parts of the board build, used ONLY to let
// Icarus elaborate top_board.v with `BOARD_BUILD defined (checks names and port widths).
// Port widths of vio_0 copy the VIO configuration in vivado_pack/scripts/step1_synth.tcl.
// Never simulate with these (they do nothing) and never give them to Vivado.
`timescale 1ns/1ps
module MMCME2_BASE #(parameter real CLKIN1_PERIOD = 10.0, parameter real CLKFBOUT_MULT_F = 10.0,
                     parameter DIVCLK_DIVIDE = 1, parameter real CLKOUT0_DIVIDE_F = 10.0) (
    input CLKIN1, input CLKFBIN, output CLKFBOUT, output CLKFBOUTB, output CLKOUT0, output CLKOUT0B,
    output CLKOUT1, output CLKOUT1B, output CLKOUT2, output CLKOUT2B, output CLKOUT3, output CLKOUT3B,
    output CLKOUT4, output CLKOUT5, output CLKOUT6, output LOCKED, input PWRDWN, input RST);
    initial $display("MMCME2_BASE stub: CLKOUT0_DIVIDE_F = %f (core clock %f MHz)",
                     CLKOUT0_DIVIDE_F, 1000.0 / CLKOUT0_DIVIDE_F);
endmodule
module BUFG (input I, output O);
endmodule
module vio_0 (input clk,
    input [15:0] probe_in0, input [15:0] probe_in1, input [15:0] probe_in2, input [47:0] probe_in3,
    input [79:0] probe_in4, input [79:0] probe_in5, input [7:0] probe_in6, input [31:0] probe_in7,
    output [0:0] probe_out0, output [0:0] probe_out1);
endmodule

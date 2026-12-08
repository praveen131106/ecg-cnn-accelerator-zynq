// tb_conv1g.v - G2 self-checking testbench for layer "conv1g" (harness: tb_layer_common.v).
// Vectors: tb/vectors/conv1g/ (subset rows 0-199 + directed corner cases), from scripts/gen_vectors.py.
`timescale 1ns/1ps
`include "net_params.vh"
module tb_conv1g #(parameter PAR = 4, parameter NB = 207) ();
    tb_layer #(.NAME("conv1g"), .K(5), .CIN(1), .COUT(16), .LIN(180), .POOL(1), .RELU_REQ(1),
               .R_SHIFT(`R_CONV1), .LSH_SPLIT(0), .LSH_LO(0), .LSH_HI(0), .PAR(PAR),
               .WFILE(`W_CONV1), .BFILE(`B_CONV1),
               .INFILE("tb/vectors/conv1g/in.mem"), .EXPFILE("tb/vectors/conv1g/exp.mem"), .NB(NB)) t ();
endmodule

// tb_conv3.v - G2 self-checking testbench for layer "conv3" (harness: tb_layer_common.v).
// Vectors: tb/vectors/conv3/ (subset rows 0-199 + directed corner cases), from scripts/gen_vectors.py.
`timescale 1ns/1ps
`include "net_params.vh"
module tb_conv3 #(parameter PAR = 4, parameter NB = 207) ();
    tb_layer #(.NAME("conv3"), .K(3), .CIN(32), .COUT(32), .LIN(42), .POOL(1), .RELU_REQ(1),
               .R_SHIFT(`R_CONV3), .LSH_SPLIT(0), .LSH_LO(0), .LSH_HI(0), .PAR(PAR),
               .WFILE(`W_CONV3), .BFILE(`B_CONV3),
               .INFILE("tb/vectors/conv3/in.mem"), .EXPFILE("tb/vectors/conv3/exp.mem"), .NB(NB)) t ();
endmodule

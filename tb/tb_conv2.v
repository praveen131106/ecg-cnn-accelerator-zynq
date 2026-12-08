// tb_conv2.v - G2 self-checking testbench for layer "conv2" (harness: tb_layer_common.v).
// Vectors: tb/vectors/conv2/ (subset rows 0-199 + directed corner cases), from scripts/gen_vectors.py.
`timescale 1ns/1ps
`include "net_params.vh"
module tb_conv2 #(parameter PAR = 4, parameter NB = 207) ();
    tb_layer #(.NAME("conv2"), .K(5), .CIN(16), .COUT(32), .LIN(88), .POOL(1), .RELU_REQ(1),
               .R_SHIFT(`R_CONV2), .LSH_SPLIT(0), .LSH_LO(0), .LSH_HI(0), .PAR(PAR),
               .WFILE(`W_CONV2), .BFILE(`B_CONV2),
               .INFILE("tb/vectors/conv2/in.mem"), .EXPFILE("tb/vectors/conv2/exp.mem"), .NB(NB)) t ();
endmodule

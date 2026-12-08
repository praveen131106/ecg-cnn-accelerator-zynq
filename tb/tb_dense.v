// tb_dense.v - G2 self-checking testbench for layer "dense" (harness: tb_layer_common.v).
// Vectors: tb/vectors/dense/ (subset rows 0-199 + directed corner cases), from scripts/gen_vectors.py.
`timescale 1ns/1ps
`include "net_params.vh"
module tb_dense #(parameter PAR = 4, parameter NB = 207) ();
    tb_layer #(.NAME("dense"), .K(1), .CIN(640), .COUT(32), .LIN(1), .POOL(0), .RELU_REQ(1),
               .R_SHIFT(`R_DENSE), .LSH_SPLIT(0), .LSH_LO(0), .LSH_HI(0), .PAR(PAR),
               .WFILE(`W_DENSE), .BFILE(`B_DENSE),
               .INFILE("tb/vectors/dense/in.mem"), .EXPFILE("tb/vectors/dense/exp.mem"), .NB(NB)) t ();
endmodule

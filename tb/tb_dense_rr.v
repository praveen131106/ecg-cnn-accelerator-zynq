// tb_dense_rr.v - G2 self-checking testbench for layer "dense_rr" (harness: tb_layer_common.v).
// Vectors: tb/vectors/dense_rr/ (subset rows 0-199 + directed corner cases), from scripts/gen_vectors.py.
`timescale 1ns/1ps
`include "net_params.vh"
module tb_dense_rr #(parameter PAR = 4, parameter NB = 207) ();
    tb_layer #(.NAME("dense_rr"), .K(1), .CIN(4), .COUT(16), .LIN(1), .POOL(0), .RELU_REQ(1),
               .R_SHIFT(`R_DENSE1), .LSH_SPLIT(`D1_SPLIT), .LSH_LO(`D1_LO), .LSH_HI(`D1_HI), .PAR(PAR),
               .WFILE(`W_DENSE1), .BFILE(`B_DENSE1),
               .INFILE("tb/vectors/dense_rr/in.mem"), .EXPFILE("tb/vectors/dense_rr/exp.mem"), .NB(NB)) t ();
endmodule

// dense_layer.v
// A dense (fully connected) layer = the generic engine with K=1 and length 1.
// Weight order (in, out) with out fastest is exactly the conv order (K, CIN, COUT) for K=1.
// RELU_REQ=1: ReLU -> floor shift -> saturate.  RELU_REQ=0: raw 32-bit acc + bias (logits).
// LSH_*: per-input left shift for inputs that live on different scales (RR features, concat).
`timescale 1ns/1ps
module dense_layer #(
    parameter NIN       = 640,
    parameter NOUT      = 32,
    parameter RELU_REQ  = 1,
    parameter R_SHIFT   = 9,
    parameter LSH_SPLIT = 0,
    parameter LSH_LO    = 0,
    parameter LSH_HI    = 0,
    parameter PAR       = 1,
    parameter WFILE     = "weights/mem/dense_weights.mem",
    parameter BFILE     = "results/golden/mem/dense_bias32.mem",
    parameter AW_IN     = (NIN  > 1) ? $clog2(NIN)  : 1,
    parameter AW_OUT    = (NOUT > 1) ? $clog2(NOUT) : 1
)(
    input  wire               clk,
    input  wire               rst,
    input  wire               start,
    output wire               busy,
    output wire               done,
    output wire [AW_IN-1:0]   in_addr,
    input  wire signed [7:0]  in_data,
    output wire               out_we,
    output wire [AW_OUT-1:0]  out_addr,
    output wire signed [31:0] out_data
);
    conv_layer_generic #(
        .K(1), .CIN(NIN), .COUT(NOUT), .LIN(1), .POOL(0), .RELU_REQ(RELU_REQ), .R_SHIFT(R_SHIFT),
        .LSH_SPLIT(LSH_SPLIT), .LSH_LO(LSH_LO), .LSH_HI(LSH_HI), .PAR(PAR),
        .WFILE(WFILE), .BFILE(BFILE)
    ) u (
        .clk(clk), .rst(rst), .start(start), .busy(busy), .done(done),
        .in_addr(in_addr), .in_data(in_data),
        .out_we(out_we), .out_addr(out_addr), .out_data(out_data)
    );
endmodule

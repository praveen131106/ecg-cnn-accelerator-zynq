// network_top.v
// The whole INT8 ECG network, built from one generic engine (conv_layer_generic.v).
//
//   beat (180 x INT8) -> conv1+pool -> conv2+pool -> conv3+pool -> flatten(640) -> dense(32) ---\
//   RR (4 x INT8) ---------------------------------------------------------------> dense_1(16) -- concat(48) -> dense_2(5) -> argmax
//
// Buffers (each: one write port, one registered read port = simple dual-port BRAM/LUTRAM):
//   bx[180] beat, brr[4] RR, b1[88*16], b2[42*32], b3[20*32] (= flatten, index t*32+c),
//   bcat[48] (dense writes 0..31, dense_1 writes 32..47: the concat costs nothing), logits[5].
// Layers run one after another; PAR (parallel MACs per layer) is the same for every layer.
//
// Loading: write the 180 beat bytes to load_addr 0..179 and the 4 RR bytes to 180..183, then
// pulse start. done pulses when pred / logits are valid. cycles = clock cycles from start to done.
`timescale 1ns/1ps
`include "net_params.vh"
module network_top #(
    parameter PAR = 4
)(
    input  wire          clk,
    input  wire          rst,
    input  wire          load_we,
    input  wire [7:0]    load_addr,
    input  wire [7:0]    load_data,
    input  wire          start,
    output reg           done,
    output reg           busy,
    output wire [2:0]    pred,
    output wire [159:0]  logits_flat,   // logit i in bits [32*i +: 32]
    output reg  [31:0]   cycles
);
    // ---------------- buffers ----------------
    reg [7:0] bx   [0:179];
    reg [7:0] brr  [0:3];
    reg [7:0] b1   [0:88*16-1];
    reg [7:0] b2   [0:42*32-1];
    reg [7:0] b3   [0:20*32-1];
    reg [7:0] bcat [0:47];
    reg [31:0] lg  [0:4];

    always @(posedge clk) begin
        if (load_we) begin
            if (load_addr < 180) bx[load_addr] <= load_data;
            else if (load_addr < 184) brr[load_addr - 180] <= load_data;
        end
    end

    // ---------------- engine wiring ----------------
    reg  [5:0] go;                                   // one start pulse per layer
    wire [5:0] bz, dn;
    wire [7:0]  a1;  wire [10:0] a2;  wire [10:0] a3;  wire [9:0] a4;  wire [1:0] a5;  wire [5:0] a6;
    reg  signed [7:0] d1, d2, d3, d4, d5, d6;
    wire w1, w2, w3, w4, w5, w6;
    wire [10:0] o1;  wire [10:0] o2;  wire [9:0] o3;  wire [4:0] o4;  wire [3:0] o5;  wire [2:0] o6;
    wire signed [31:0] q1, q2, q3, q4, q5, q6;

    always @(posedge clk) begin                      // registered reads (1-cycle latency)
        d1 <= bx[a1];  d2 <= b1[a2];  d3 <= b2[a3];  d4 <= b3[a4];  d5 <= brr[a5];  d6 <= bcat[a6];
    end
    always @(posedge clk) begin                      // writes
        if (w1) b1[o1] <= q1[7:0];
        if (w2) b2[o2] <= q2[7:0];
        if (w3) b3[o3] <= q3[7:0];
        if (w4) bcat[o4] <= q4[7:0];
        if (w5) bcat[32 + o5] <= q5[7:0];
        if (w6) lg[o6] <= q6;
    end

    conv_layer_generic #(.K(5), .CIN(1),  .COUT(16), .LIN(180), .POOL(1), .RELU_REQ(1), .R_SHIFT(`R_CONV1),
        .PAR(PAR), .WFILE(`W_CONV1), .BFILE(`B_CONV1)) L1 (.clk(clk), .rst(rst), .start(go[0]),
        .busy(bz[0]), .done(dn[0]), .in_addr(a1), .in_data(d1), .out_we(w1), .out_addr(o1), .out_data(q1));
    conv_layer_generic #(.K(5), .CIN(16), .COUT(32), .LIN(88),  .POOL(1), .RELU_REQ(1), .R_SHIFT(`R_CONV2),
        .PAR(PAR), .WFILE(`W_CONV2), .BFILE(`B_CONV2)) L2 (.clk(clk), .rst(rst), .start(go[1]),
        .busy(bz[1]), .done(dn[1]), .in_addr(a2), .in_data(d2), .out_we(w2), .out_addr(o2), .out_data(q2));
    conv_layer_generic #(.K(3), .CIN(32), .COUT(32), .LIN(42),  .POOL(1), .RELU_REQ(1), .R_SHIFT(`R_CONV3),
        .PAR(PAR), .WFILE(`W_CONV3), .BFILE(`B_CONV3)) L3 (.clk(clk), .rst(rst), .start(go[2]),
        .busy(bz[2]), .done(dn[2]), .in_addr(a3), .in_data(d3), .out_we(w3), .out_addr(o3), .out_data(q3));
    dense_layer #(.NIN(640), .NOUT(32), .RELU_REQ(1), .R_SHIFT(`R_DENSE), .PAR(PAR),
        .WFILE(`W_DENSE), .BFILE(`B_DENSE)) L4 (.clk(clk), .rst(rst), .start(go[3]),
        .busy(bz[3]), .done(dn[3]), .in_addr(a4), .in_data(d4), .out_we(w4), .out_addr(o4), .out_data(q4));
    dense_layer #(.NIN(4), .NOUT(16), .RELU_REQ(1), .R_SHIFT(`R_DENSE1),
        .LSH_SPLIT(`D1_SPLIT), .LSH_LO(`D1_LO), .LSH_HI(`D1_HI), .PAR(PAR),
        .WFILE(`W_DENSE1), .BFILE(`B_DENSE1)) L5 (.clk(clk), .rst(rst), .start(go[4]),
        .busy(bz[4]), .done(dn[4]), .in_addr(a5), .in_data(d5), .out_we(w5), .out_addr(o5), .out_data(q5));
    dense_layer #(.NIN(48), .NOUT(5), .RELU_REQ(0), .R_SHIFT(0),
        .LSH_SPLIT(`D2_SPLIT), .LSH_LO(`D2_LO), .LSH_HI(`D2_HI), .PAR(PAR),
        .WFILE(`W_DENSE2), .BFILE(`B_DENSE2)) L6 (.clk(clk), .rst(rst), .start(go[5]),
        .busy(bz[5]), .done(dn[5]), .in_addr(a6), .in_data(d6), .out_we(w6), .out_addr(o6), .out_data(q6));

    assign logits_flat = {lg[4], lg[3], lg[2], lg[1], lg[0]};
    argmax5 am (.logits(logits_flat), .idx(pred));

    // ---------------- sequencer: L1 -> L2 -> L3 -> dense -> dense_1 -> dense_2 ----------------
    reg [2:0] stage;     // which layer is running
    always @(posedge clk) begin
        if (rst) begin
            go <= 0; busy <= 1'b0; done <= 1'b0; stage <= 0; cycles <= 0;
        end else begin
            go   <= 0;
            done <= 1'b0;
            if (busy) cycles <= cycles + 1;
            if (!busy && start) begin
                busy <= 1'b1; stage <= 0; go[0] <= 1'b1; cycles <= 0;
            end else if (busy && dn[stage]) begin
                if (stage == 5) begin
                    busy <= 1'b0; done <= 1'b1;
                end else begin
                    stage <= stage + 1;
                    go[stage + 1] <= 1'b1;
                end
            end
        end
    end
endmodule

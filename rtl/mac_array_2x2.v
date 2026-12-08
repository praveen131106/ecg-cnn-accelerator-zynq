// mac_array_2x2.v
// First rung on the ladder toward the full parameterized array
// (2x2 -> 4x4 -> 8x8). Four copies of the already-verified mac_pe,
// wired to compute a 2x2 matrix-vector product in one cycle:
//
//   [acc0]   [w00 w01] [a0]
//   [acc1] = [w10 w11] [a1]
//
// No new arithmetic here - if mac_pe is correct, this is correct as
// long as the wiring matches the formula above.

module mac_array_2x2 #(
    parameter DATA_W = 8,
    parameter ACC_W  = 32
)(
    input  wire                     clk,
    input  wire                     rst_n,
    input  wire                     valid,
    input  wire signed [DATA_W-1:0] a0, a1,     // 2 activations, shared down columns
    input  wire signed [DATA_W-1:0] w00, w01,   // row 0 weights
    input  wire signed [DATA_W-1:0] w10, w11,   // row 1 weights
    output wire signed [ACC_W-1:0]  acc0, acc1  // 2 row outputs
);

    wire signed [ACC_W-1:0] p00, p01, p10, p11;

    // clear = valid on every PE: this array computes one full
    // matrix-vector product per cycle, no time-accumulation yet.
    mac_pe #(.DATA_W(DATA_W), .ACC_W(ACC_W)) pe00
        (.clk(clk), .rst_n(rst_n), .clear(valid), .valid(valid), .a(a0), .w(w00), .acc(p00));
    mac_pe #(.DATA_W(DATA_W), .ACC_W(ACC_W)) pe01
        (.clk(clk), .rst_n(rst_n), .clear(valid), .valid(valid), .a(a1), .w(w01), .acc(p01));
    mac_pe #(.DATA_W(DATA_W), .ACC_W(ACC_W)) pe10
        (.clk(clk), .rst_n(rst_n), .clear(valid), .valid(valid), .a(a0), .w(w10), .acc(p10));
    mac_pe #(.DATA_W(DATA_W), .ACC_W(ACC_W)) pe11
        (.clk(clk), .rst_n(rst_n), .clear(valid), .valid(valid), .a(a1), .w(w11), .acc(p11));

    // Row adders: sum each row's two columns into one output.
    assign acc0 = p00 + p01;
    assign acc1 = p10 + p11;

endmodule

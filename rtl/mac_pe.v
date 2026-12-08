// mac_pe.v
// Week 5, Task B - the single multiply-accumulate unit that every
// larger version of the accelerator (2x2, 4x4, 8x8 array) is built
// out of copies of. Get this one unit provably correct first.

module mac_pe #(
    parameter DATA_W = 8,     // INT8 activations and weights
    parameter ACC_W  = 32     // wide enough that summing hundreds
)(                             // of products cannot overflow
    input  wire                     clk,
    input  wire                     rst_n,
    input  wire                     clear,   // start a new accumulation
    input  wire                     valid,   // a and w are valid this cycle
    input  wire signed [DATA_W-1:0] a,       // activation
    input  wire signed [DATA_W-1:0] w,       // weight
    output reg  signed [ACC_W-1:0]  acc
);

    // signed is not optional here: INT8 weights range -128..127,
    // and unsigned multiplication would silently give wrong answers
    // for every negative weight.
    wire signed [2*DATA_W-1:0] prod = a * w;

    always @(posedge clk) begin
        if (!rst_n)
            acc <= 0;
        else if (clear)
            acc <= valid ? prod : 0;   // first product of a new sum (plain 0: a {..} concat would be unsigned)
        else if (valid)
            acc <= acc + prod;                      // accumulate
    end

endmodule

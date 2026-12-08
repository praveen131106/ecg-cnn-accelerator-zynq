// argmax5.v
// Index of the largest of 5 signed 32-bit logits. Ties: the LOWEST index wins
// (only a strictly greater value replaces the current best), same as numpy argmax.
// Classes: 0=N, 1=S, 2=V, 3=F, 4=Q.
`timescale 1ns/1ps
module argmax5 (
    input  wire [5*32-1:0] logits,   // logit i in bits [32*i +: 32]
    output reg  [2:0]      idx
);
    integer i;
    reg signed [31:0] best, cur;
    always @* begin
        idx  = 3'd0;
        best = $signed(logits[31:0]);
        for (i = 1; i < 5; i = i + 1) begin
            cur = $signed(logits[32*i +: 32]);
            if (cur > best) begin
                best = cur;
                idx  = i[2:0];
            end
        end
    end
endmodule

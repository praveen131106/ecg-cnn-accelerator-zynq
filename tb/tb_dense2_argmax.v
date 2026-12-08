// tb_dense2_argmax.v - G2 self-checking testbench for dense_2 (raw logits) + argmax5.
// Part 1: the engine on 210 vectors (subset rows 0-199, directed corners, and the 3 real DS2
//         beats whose top two logits tie). Checks all 5 logits AND the class.
// Part 2: argmax5 alone on directed vectors: ties (lowest index wins), all equal,
//         negative values, and the 32-bit extremes.
`timescale 1ns/1ps
`include "net_params.vh"
module tb_dense2_argmax #(parameter PAR = 4, parameter NB = 210) ();
    localparam INSZ = 48, EXPW = 6;
    reg clk = 0;
    always #5 clk = ~clk;
    reg rst = 1, start = 0;
    reg [7:0]  inmem  [0:NB*INSZ-1];
    reg [31:0] expmem [0:NB*EXPW-1];
    initial begin
        $readmemh("tb/vectors/dense2/in.mem", inmem);
        $readmemh("tb/vectors/dense2/exp.mem", expmem);
    end
    integer vbase = 0, v, a, mism = 0, werr = 0, pmis = 0, nwr, cyc = 0;
    wire [5:0] in_addr;
    reg signed [7:0] in_data;
    always @(posedge clk) in_data <= inmem[vbase + in_addr];
    wire busy, done, we;
    wire [2:0] wa;
    wire signed [31:0] wd;
    reg [31:0] lg [0:4];
    always @(posedge clk) if (busy) cyc = cyc + 1;

    dense_layer #(.NIN(48), .NOUT(5), .RELU_REQ(0), .R_SHIFT(0),
                  .LSH_SPLIT(`D2_SPLIT), .LSH_LO(`D2_LO), .LSH_HI(`D2_HI), .PAR(PAR),
                  .WFILE(`W_DENSE2), .BFILE(`B_DENSE2)) dut (
        .clk(clk), .rst(rst), .start(start), .busy(busy), .done(done), .in_addr(in_addr),
        .in_data(in_data), .out_we(we), .out_addr(wa), .out_data(wd));
    always @(posedge clk) if (we) begin
        nwr = nwr + 1;
        if (wa > 4) werr = werr + 1; else lg[wa] <= wd;
    end

    wire [159:0] lflat = {lg[4], lg[3], lg[2], lg[1], lg[0]};
    wire [2:0]   cls;
    argmax5 am (.logits(lflat), .idx(cls));

    // directed argmax5 vectors (separate instance, combinational)
    reg  [159:0] dv;
    wire [2:0]   dcls;
    argmax5 am2 (.logits(dv), .idx(dcls));
    integer dmis = 0, dn = 0;
    task dcheck(input signed [31:0] l0, l1, l2, l3, l4, input [2:0] want);
        begin
            dv = {l4, l3, l2, l1, l0};
            #1;
            dn = dn + 1;
            if (dcls !== want) begin
                dmis = dmis + 1;
                $display("  ARGMAX MISMATCH [%0d %0d %0d %0d %0d]: rtl %0d want %0d", l0, l1, l2, l3, l4, dcls, want);
            end
        end
    endtask

    initial begin
        repeat (3) @(posedge clk); rst = 0; @(posedge clk);
        for (v = 0; v < NB; v = v + 1) begin
            vbase = v * INSZ; nwr = 0;
            @(negedge clk) start = 1; @(negedge clk) start = 0; @(posedge done);
            @(negedge clk);
            if (nwr != 5) werr = werr + 1;
            for (a = 0; a < 5; a = a + 1)
                if (lg[a] !== expmem[v * EXPW + a]) begin
                    mism = mism + 1;
                    if (mism <= 10) $display("  MISMATCH dense2 vec %0d logit %0d: rtl %0d golden %0d",
                                             v, a, $signed(lg[a]), $signed(expmem[v * EXPW + a]));
                end
            if ({29'd0, cls} !== expmem[v * EXPW + 5]) begin
                pmis = pmis + 1;
                $display("  CLASS MISMATCH vec %0d: rtl %0d golden %0d", v, cls, expmem[v * EXPW + 5]);
            end
            if (v >= NB - 3)
                $display("  tie vector %0d: logits [%0d %0d %0d %0d %0d] -> class %0d (golden %0d)", v,
                         $signed(lg[0]), $signed(lg[1]), $signed(lg[2]), $signed(lg[3]), $signed(lg[4]),
                         cls, expmem[v * EXPW + 5]);
        end
        // Part 2: directed argmax ties and extremes
        dcheck(0, 0, 0, 0, 0, 0);                                   // all equal -> 0
        dcheck(-1, -1, -1, -1, -1, 0);                              // all equal negative -> 0
        dcheck(5, 9, 9, 1, 0, 1);                                   // tie 1/2 -> 1
        dcheck(7, 3, 7, 7, 7, 0);                                   // tie 0/2/3/4 -> 0
        dcheck(-5, -3, -3, -9, -3, 1);                              // negative tie 1/2/4 -> 1
        dcheck(1, 2, 3, 4, 4, 3);                                   // tie 3/4 -> 3
        dcheck(0, 0, 0, 0, 1, 4);                                   // max last
        dcheck(-2147483648, -2147483648, -2147483648, -2147483648, 2147483647, 4);
        dcheck(2147483647, 0, 0, 2147483647, 0, 0);                 // tie at +max -> 0
        dcheck(-2147483648, -2147483648, -2147483648, -2147483648, -2147483648, 0);
        dcheck(-2147483648, -2147483647, -2147483648, -2147483648, -2147483648, 1);
        dcheck(-14, -5790, 920, 920, -3415, 2);                     // DS2 beat 31307 pattern
        $display("dense2_argmax PAR=%0d: %0d vectors, %0d logits checked, logit mismatches %0d, class mismatches %0d, write errors %0d, directed argmax %0d/%0d ok, cycles/vector %0d -> %s",
                 PAR, NB, NB * 5, mism, pmis, werr, dn - dmis, dn, cyc / NB,
                 (mism == 0 && pmis == 0 && werr == 0 && dmis == 0) ? "PASS" : "FAIL");
        $finish;
    end
endmodule

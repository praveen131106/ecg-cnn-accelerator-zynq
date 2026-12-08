// tb_network.v - G3 self-checking testbench for the WHOLE network (network_top.v).
// For each subset row ROW0 .. ROW0+NB-1 (tb/vectors/network, from scripts/gen_vectors.py):
//   load 180 beat bytes + 4 RR bytes, pulse start, wait for done,
//   compare all 5 logits and the class with python/golden_model.py, count cycles.
// Writes one line per beat to OUTFILE: "row class logit0 .. logit4 cycles".
// Summary line ends in PASS (every logit identical) or FAIL.
`timescale 1ns/1ps
module tb_network #(
    parameter PAR     = 4,
    parameter ROW0    = 0,
    parameter NB      = 2000,
    parameter NTOT    = 2000,                       // rows in the vector files
    parameter OUTFILE = "results/g3/rtl_out.txt"
) ();
    localparam INSZ = 184, EXPW = 6;
    reg clk = 0;
    always #5 clk = ~clk;
    reg rst = 1, start = 0, load_we = 0;
    reg [7:0] load_addr = 0, load_data = 0;
    reg [7:0]  inmem  [0:NTOT*INSZ-1];
    reg [31:0] expmem [0:NTOT*EXPW-1];
    initial begin
        $readmemh("tb/vectors/network/in.mem", inmem);
        $readmemh("tb/vectors/network/exp.mem", expmem);
    end
    wire done, busy;
    wire [2:0] pred;
    wire [159:0] lf;
    wire [31:0] cycles;
    network_top #(.PAR(PAR)) dut (
        .clk(clk), .rst(rst), .load_we(load_we), .load_addr(load_addr), .load_data(load_data),
        .start(start), .done(done), .busy(busy), .pred(pred), .logits_flat(lf), .cycles(cycles));

    integer r, a, fd, lmis = 0, pmis = 0, bad_beats = 0, cmin = 0, cmax = 0, bad;
    initial begin
        fd = $fopen(OUTFILE, "w");
        repeat (3) @(posedge clk); rst = 0; @(posedge clk);
        for (r = ROW0; r < ROW0 + NB; r = r + 1) begin
            for (a = 0; a < INSZ; a = a + 1) begin
                @(negedge clk); load_we = 1; load_addr = a; load_data = inmem[r * INSZ + a];
            end
            @(negedge clk) load_we = 0;
            @(negedge clk) start = 1;
            @(negedge clk) start = 0;
            @(posedge done);
            @(negedge clk);
            bad = 0;
            for (a = 0; a < 5; a = a + 1)
                if (lf[32*a +: 32] !== expmem[r * EXPW + a]) begin
                    lmis = lmis + 1; bad = 1;
                    if (lmis <= 10) $display("  MISMATCH row %0d logit %0d: rtl %0d golden %0d", r, a,
                                             $signed(lf[32*a +: 32]), $signed(expmem[r * EXPW + a]));
                end
            if ({29'd0, pred} !== expmem[r * EXPW + 5]) begin pmis = pmis + 1; bad = 1; end
            bad_beats = bad_beats + bad;
            if (r == ROW0 || cycles < cmin) cmin = cycles;
            if (cycles > cmax) cmax = cycles;
            $fwrite(fd, "%0d %0d %0d %0d %0d %0d %0d %0d\n", r, pred,
                    $signed(lf[31:0]), $signed(lf[63:32]), $signed(lf[95:64]),
                    $signed(lf[127:96]), $signed(lf[159:128]), cycles);
            $fflush(fd);
        end
        $fclose(fd);
        $display("network PAR=%0d rows %0d-%0d: %0d beats, %0d logits checked, logit mismatches %0d, class mismatches %0d, beats not identical %0d, cycles/beat min %0d max %0d -> %s",
                 PAR, ROW0, ROW0 + NB - 1, NB, NB * 5, lmis, pmis, bad_beats, cmin, cmax,
                 (lmis == 0 && pmis == 0) ? "PASS" : "FAIL");
        $finish;
    end
endmodule

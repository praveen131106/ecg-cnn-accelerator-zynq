// tb_concat.v - G2 self-checking testbench for the concat stage.
// In hardware the concat is pure addressing: dense writes bcat[0..31], dense_1 (RR branch)
// writes bcat[32..47]. This test runs both real engines into ONE 48-entry buffer and checks the
// whole buffer against the golden concat (order [dense(32), dense_1(16)], HARDWARE_SPEC 1).
// Input per vector: 640 flatten bytes then 4 RR bytes.  Expected: 48 values.
`timescale 1ns/1ps
`include "net_params.vh"
module tb_concat #(parameter PAR = 4, parameter NB = 207) ();
    localparam INSZ = 644, OUTSZ = 48;
    reg clk = 0;
    always #5 clk = ~clk;
    reg rst = 1, st_d = 0, st_r = 0;
    reg [7:0]  inmem  [0:NB*INSZ-1];
    reg [31:0] expmem [0:NB*OUTSZ-1];
    reg [7:0]  bcat   [0:47];
    reg        seen   [0:47];
    initial begin
        $readmemh("tb/vectors/concat/in.mem", inmem);
        $readmemh("tb/vectors/concat/exp.mem", expmem);
    end
    integer vbase = 0, v, a, mism = 0, werr = 0, cyc = 0;

    wire [9:0] ad_d; wire [1:0] ad_r;
    reg signed [7:0] in_d, in_r;
    always @(posedge clk) begin
        in_d <= inmem[vbase + ad_d];
        in_r <= inmem[vbase + 640 + ad_r];
    end
    wire bz_d, dn_d, we_d, bz_r, dn_r, we_r;
    wire [4:0] wa_d; wire [3:0] wa_r;
    wire signed [31:0] wd_d, wd_r;
    always @(posedge clk) if (bz_d | bz_r) cyc = cyc + 1;

    dense_layer #(.NIN(640), .NOUT(32), .RELU_REQ(1), .R_SHIFT(`R_DENSE), .PAR(PAR),
                  .WFILE(`W_DENSE), .BFILE(`B_DENSE)) u_dense (
        .clk(clk), .rst(rst), .start(st_d), .busy(bz_d), .done(dn_d), .in_addr(ad_d), .in_data(in_d),
        .out_we(we_d), .out_addr(wa_d), .out_data(wd_d));
    dense_layer #(.NIN(4), .NOUT(16), .RELU_REQ(1), .R_SHIFT(`R_DENSE1),
                  .LSH_SPLIT(`D1_SPLIT), .LSH_LO(`D1_LO), .LSH_HI(`D1_HI), .PAR(PAR),
                  .WFILE(`W_DENSE1), .BFILE(`B_DENSE1)) u_rr (
        .clk(clk), .rst(rst), .start(st_r), .busy(bz_r), .done(dn_r), .in_addr(ad_r), .in_data(in_r),
        .out_we(we_r), .out_addr(wa_r), .out_data(wd_r));

    always @(posedge clk) begin
        if (we_d) begin
            if (seen[wa_d]) werr = werr + 1;
            bcat[wa_d] <= wd_d[7:0]; seen[wa_d] = 1'b1;
            if (wd_d > 127 || wd_d < 0) werr = werr + 1;   // requantized values must fit 0..127
        end
        if (we_r) begin
            if (seen[32 + wa_r]) werr = werr + 1;
            bcat[32 + wa_r] <= wd_r[7:0]; seen[32 + wa_r] = 1'b1;
            if (wd_r > 127 || wd_r < 0) werr = werr + 1;
        end
    end

    initial begin
        repeat (3) @(posedge clk); rst = 0; @(posedge clk);
        for (v = 0; v < NB; v = v + 1) begin
            for (a = 0; a < 48; a = a + 1) seen[a] = 1'b0;
            vbase = v * INSZ;
            @(negedge clk) st_d = 1; @(negedge clk) st_d = 0; @(posedge dn_d);
            @(negedge clk) st_r = 1; @(negedge clk) st_r = 0; @(posedge dn_r);
            @(negedge clk);
            for (a = 0; a < 48; a = a + 1) begin
                if (!seen[a]) werr = werr + 1;
                if ({24'd0, bcat[a]} !== expmem[v * OUTSZ + a]) begin
                    mism = mism + 1;
                    if (mism <= 10) $display("  MISMATCH concat vec %0d idx %0d: rtl %0d golden %0d",
                                             v, a, bcat[a], expmem[v * OUTSZ + a]);
                end
            end
        end
        $display("concat PAR=%0d: %0d vectors, %0d values checked, mismatches %0d, write errors %0d, cycles/vector %0d -> %s",
                 PAR, NB, NB * 48, mism, werr, cyc / NB, (mism == 0 && werr == 0) ? "PASS" : "FAIL");
        $finish;
    end
endmodule

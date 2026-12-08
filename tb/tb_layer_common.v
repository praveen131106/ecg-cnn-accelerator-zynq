// tb_layer_common.v
// Shared self-checking harness for one conv_layer_generic layer (used by tb_conv1g, tb_conv2,
// tb_conv3, tb_dense, tb_dense_rr). For every vector it:
//   - serves the input buffer with 1-cycle latency (like a BRAM),
//   - pulses start and waits for done,
//   - compares EVERY written value with the golden value (exp.mem, from python/golden_model.py),
//   - checks every output address is written exactly once and nothing out of range.
// Prints one summary line ending in PASS or FAIL, and the mismatch count.
`timescale 1ns/1ps
module tb_layer #(
    parameter NAME = "layer",
    parameter K = 5, CIN = 16, COUT = 32, LIN = 88, POOL = 1, RELU_REQ = 1, R_SHIFT = 8,
    parameter LSH_SPLIT = 0, LSH_LO = 0, LSH_HI = 0, PAR = 1,
    parameter WFILE = "", BFILE = "", INFILE = "", EXPFILE = "",
    parameter NB = 207
);
    localparam LCONV = LIN - K + 1;
    localparam LOUT  = POOL ? (LCONV / 2) : LCONV;
    localparam INSZ  = LIN * CIN;
    localparam OUTSZ = LOUT * COUT;
    localparam AW_IN  = (INSZ  > 1) ? $clog2(INSZ)  : 1;
    localparam AW_OUT = (OUTSZ > 1) ? $clog2(OUTSZ) : 1;

    reg clk = 0;
    always #5 clk = ~clk;
    reg rst = 1, start = 0;

    reg [7:0]  inmem  [0:NB*INSZ-1];
    reg [31:0] expmem [0:NB*OUTSZ-1];
    reg        seen   [0:OUTSZ-1];
    initial begin
        $readmemh(INFILE, inmem);
        $readmemh(EXPFILE, expmem);
    end

    wire [AW_IN-1:0]  in_addr;
    reg  signed [7:0] in_data;
    wire busy, done, out_we;
    wire [AW_OUT-1:0] out_addr;
    wire signed [31:0] out_data;
    integer vbase = 0, ebase = 0;
    always @(posedge clk) in_data <= inmem[vbase + in_addr];

    conv_layer_generic #(
        .K(K), .CIN(CIN), .COUT(COUT), .LIN(LIN), .POOL(POOL), .RELU_REQ(RELU_REQ), .R_SHIFT(R_SHIFT),
        .LSH_SPLIT(LSH_SPLIT), .LSH_LO(LSH_LO), .LSH_HI(LSH_HI), .PAR(PAR),
        .WFILE(WFILE), .BFILE(BFILE)
    ) dut (
        .clk(clk), .rst(rst), .start(start), .busy(busy), .done(done),
        .in_addr(in_addr), .in_data(in_data),
        .out_we(out_we), .out_addr(out_addr), .out_data(out_data)
    );

    integer mism = 0, werr = 0, nwr = 0, checked = 0, shown = 0, v, a;
    integer cyc = 0, cyc_first = 0;
    always @(posedge clk) if (busy) cyc = cyc + 1;

    always @(posedge clk) if (out_we) begin
        nwr = nwr + 1;
        if (out_addr >= OUTSZ) begin
            werr = werr + 1;
        end else begin
            if (seen[out_addr]) werr = werr + 1;
            seen[out_addr] = 1'b1;
            checked = checked + 1;
            if (out_data !== expmem[ebase + out_addr]) begin
                mism = mism + 1;
                if (shown < 10) begin
                    shown = shown + 1;
                    $display("  MISMATCH %s vec %0d addr %0d (pos %0d ch %0d): rtl %0d  golden %0d",
                             NAME, v, out_addr, out_addr / COUT, out_addr % COUT,
                             out_data, $signed(expmem[ebase + out_addr]));
                end
            end
        end
    end

    initial begin
        repeat (3) @(posedge clk);
        rst = 0;
        @(posedge clk);
        for (v = 0; v < NB; v = v + 1) begin
            for (a = 0; a < OUTSZ; a = a + 1) seen[a] = 1'b0;
            nwr = 0;
            vbase = v * INSZ;
            ebase = v * OUTSZ;
            if (v == 1) cyc_first = cyc;
            @(negedge clk) start = 1;
            @(negedge clk) start = 0;
            @(posedge done);
            @(negedge clk);
            if (nwr != OUTSZ) begin
                werr = werr + 1;
                $display("  WRITE COUNT %s vec %0d: %0d writes, expected %0d", NAME, v, nwr, OUTSZ);
            end
            for (a = 0; a < OUTSZ; a = a + 1)
                if (!seen[a]) werr = werr + 1;
        end
        $display("%s PAR=%0d: %0d vectors, %0d values checked, mismatches %0d, write errors %0d, cycles/vector %0d -> %s",
                 NAME, PAR, NB, checked, mism, werr, cyc_first,
                 (mism == 0 && werr == 0 && checked == NB * OUTSZ) ? "PASS" : "FAIL");
        $finish;
    end
endmodule

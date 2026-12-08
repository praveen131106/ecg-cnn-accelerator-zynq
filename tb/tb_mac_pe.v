// tb_mac_pe.v
// Week 5, Task B - self-checking testbench. It tells you PASS or FAIL
// directly; you should not need to read a waveform to know the result.

`timescale 1ns/1ps

module tb_mac_pe;

    reg clk = 0, rst_n = 0, clear = 0, valid = 0;
    reg  signed [7:0]  a, w;
    wire signed [31:0] acc;
    integer i;
    reg signed [31:0] expected;

    mac_pe dut (
        .clk   (clk),
        .rst_n (rst_n),
        .clear (clear),
        .valid (valid),
        .a     (a),
        .w     (w),
        .acc   (acc)
    );

    always #5 clk = ~clk;   // 100 MHz

    initial begin
        #20 rst_n = 1;
        expected = 0;

        for (i = 0; i < 100; i = i + 1) begin
            @(negedge clk);
            a     = $random;
            w     = $random;
            valid = 1;
            clear = (i == 0);
            expected = (i == 0) ? a * w : expected + a * w;

            @(posedge clk);
            #1;   // let acc settle after the clock edge before checking

            if (acc !== expected) begin
                $display("FAIL at vector %0d: got %0d expected %0d", i, acc, expected);
                $display("  (fails at vector 0 -> check the clear logic)");
                $display("  (fails at a later vector -> check signed arithmetic)");
                $finish;
            end
        end

        $display("PASS - all 100 vectors matched");
        $finish;
    end

endmodule

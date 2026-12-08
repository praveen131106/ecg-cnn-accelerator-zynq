// tb_mac_array_2x2.v
// Same self-checking pattern as tb_mac_pe.v: random vectors, compute
// the expected result independently in the testbench, compare, and
// report PASS or FAIL directly.

`timescale 1ns/1ps

module tb_mac_array_2x2;

    reg clk = 0, rst_n = 0, valid = 0;
    reg  signed [7:0]  a0, a1, w00, w01, w10, w11;
    wire signed [31:0] acc0, acc1;
    integer i;
    reg signed [31:0] exp0, exp1;

    mac_array_2x2 dut (
        .clk   (clk),
        .rst_n (rst_n),
        .valid (valid),
        .a0(a0), .a1(a1),
        .w00(w00), .w01(w01), .w10(w10), .w11(w11),
        .acc0(acc0), .acc1(acc1)
    );

    always #5 clk = ~clk;   // 100 MHz

    initial begin
        #20 rst_n = 1;

        for (i = 0; i < 100; i = i + 1) begin
            @(negedge clk);
            a0  = $random; a1  = $random;
            w00 = $random; w01 = $random;
            w10 = $random; w11 = $random;
            valid = 1;

            exp0 = a0 * w00 + a1 * w01;
            exp1 = a0 * w10 + a1 * w11;

            @(posedge clk);   // PE outputs register here
            #1;               // let the row adders settle

            if (acc0 !== exp0 || acc1 !== exp1) begin
                $display("FAIL at vector %0d: acc0=%0d exp0=%0d  acc1=%0d exp1=%0d",
                        i, acc0, exp0, acc1, exp1);
                $finish;
            end
        end

        $display("PASS - all 100 vectors matched");
        $finish;
    end

endmodule

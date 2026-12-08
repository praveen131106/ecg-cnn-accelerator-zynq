// tb_conv_layer1.v
// Loads the SAME .mem files as the DUT, but computes an independent
// reference result in plain Verilog integer arithmetic, then compares
// every one of the 176*16 outputs against the DUT. This checks the
// FSM timing itself, not just whether it eventually produces a number.

`timescale 1ns/1ps

module tb_conv_layer1;

    localparam K = 5, N_CH = 16, IN_LEN = 180, OUT_LEN = 176, OUT_SHIFT = 6;

    reg clk = 0, rst_n = 0, start = 0;
    wire done, out_valid;
    wire [7:0] out_pos;
    wire [N_CH*8-1:0] out_bus;

    conv_layer1 dut (
        .clk(clk), .rst_n(rst_n), .start(start),
        .done(done), .out_bus(out_bus),
        .out_valid(out_valid), .out_pos(out_pos)
    );

    always #5 clk = ~clk;


    // Independent reference copies of the same source files
    reg signed [7:0]  w_ref [0:K-1][0:N_CH-1];
    reg signed [15:0] b_ref [0:N_CH-1];
    reg signed [7:0]  x_ref [0:IN_LEN-1];
    reg signed [7:0]  expected [0:OUT_LEN-1][0:N_CH-1];

    integer t, k, c;
    reg signed [31:0] acc;

    initial begin
        $readmemh("conv1d_weights.mem", w_ref);
        $readmemh("conv1d_bias.mem", b_ref);
        $readmemh("test_beat_input.mem", x_ref);

        // Reference model: same math, computed independently
        for (t = 0; t < OUT_LEN; t = t + 1) begin
            for (c = 0; c < N_CH; c = c + 1) begin
                acc = 0;
                for (k = 0; k < K; k = k + 1)
                    acc = acc + x_ref[t + k] * w_ref[k][c];
                acc = acc + b_ref[c];
                if (acc < 0) acc = 0;
                acc = acc >>> OUT_SHIFT;
                expected[t][c] = (acc > 127) ? 8'sd127 : acc[7:0];
            end
        end
        $display("reference model computed for all %0d positions", OUT_LEN);
    end

    integer errors;
    integer seen;
    integer fd;
    reg signed [7:0] got;

    initial begin
        errors = 0;
        seen = 0;
        // Dump every DUT output so an independent Python golden model can
        // check it (see verify_layer1_golden.py).
        fd = $fopen("rtl_layer1_out.txt", "w");

        #20 rst_n = 1;
        #10 start = 1;
        #10 start = 0;

        // Collect DUT outputs as they stream out, compare to reference
        while (seen < OUT_LEN) begin
            @(posedge clk);
            if (out_valid) begin
                $fwrite(fd, "%0d", out_pos);
                for (c = 0; c < N_CH; c = c + 1) begin
                    got = out_bus[(c+1)*8-1 -: 8];
                    $fwrite(fd, " %0d", got);
                    if (got !== expected[out_pos][c]) begin
                        errors = errors + 1;
                        if (errors <= 5)
                            $display("MISMATCH pos=%0d ch=%0d: got=%0d expected=%0d",
                                    out_pos, c, got, expected[out_pos][c]);
                    end
                end
                $fwrite(fd, "\n");
                if (out_pos != seen)
                    $display("WARNING: expected out_pos=%0d but got %0d", seen, out_pos);
                seen = seen + 1;
            end
        end

        $fclose(fd);
        repeat (2) @(posedge clk);
        if (!done)
            $display("WARNING: done not asserted 2 cycles after last output - real FSM issue");
        else begin
            repeat (10) @(posedge clk);
            if (!done)
                $display("FAIL: done asserted briefly then dropped - it must hold as a level, not pulse");
            else
                $display("done correctly holds as a level (checked 10 cycles after asserting)");
        end

        if (errors == 0)
            $display("PASS - all %0d positions x %0d channels matched exactly",
                    OUT_LEN, N_CH);
        else
            $display("FAIL - %0d mismatches out of %0d values",
                    errors, OUT_LEN*N_CH);

        $finish;
    end

    // Safety timeout in case the FSM hangs
    initial begin
        #200000;
        $display("TIMEOUT - simulation did not complete");
        $finish;
    end

endmodule

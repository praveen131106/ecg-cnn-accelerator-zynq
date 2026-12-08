// tb_top_board.v - G5 self-checking testbench for the board top level (rtl/top_board.v).
//
// PASS only if ALL of these hold:
//   1. the demo ROM is NOT all zeros (a wrong $readmemh path builds silently with zeros),
//      and the label ROM contains every class 0..4
//   2. the run finishes, beats_done == NBEATS
//   3. matches with golden == NBEATS (every hardware class == python/golden_model.py class)
//   4. label-correct count == the golden model's count for the same beats (demo_params.vh)
//   5. predicted and true-label histograms == golden (demo_params.vh)
//   6. LEDs: LD0 finished, LD1 all-match, LD3 ROM non-zero, LD5 correct-count OK, LD7 (error) off
// Reports total network cycles, cycles per beat and wall-clock cycles of the run.
// Simulation only: the MMCM and the VIO are not instantiated (no `BOARD_BUILD).
`timescale 1ns/1ps
`include "demo_params.vh"
module tb_top_board;
    localparam NB = `DEMO_NBEATS;
    reg clk = 0;
    always #5 clk = ~clk;
    wire [7:0] led;

    top_board #(.PAR(4)) dut (.clk(clk), .led(led));

    integer i, nz, errors, lab_seen;
    reg [4:0] labs;
    reg [15:0] hp [0:4];
    reg [15:0] hl [0:4];
    initial begin
        errors = 0;
        #1;
        // ---- check 1: the ROM really holds data
        nz = 0;
        for (i = 0; i < NB * 184; i = i + 1)
            if (dut.beats_rom[i] !== 8'h00 && dut.beats_rom[i] !== 8'hxx) nz = nz + 1;
        labs = 0;
        for (i = 0; i < NB; i = i + 1)
            if (dut.meta_rom[i][2:0] < 5) labs = labs | (5'b1 << dut.meta_rom[i][2:0]);
        $display("ROM check: %0d of %0d beat bytes are non-zero; label classes present mask = %b",
                 nz, NB * 184, labs);
        if (nz < NB * 184 / 2) begin
            $display("  ROM ERROR: beat ROM is (mostly) zeros or undefined - $readmemh path wrong?");
            errors = errors + 1;
        end
        if (labs !== 5'b11111) begin
            $display("  ROM ERROR: label ROM does not contain all 5 classes");
            errors = errors + 1;
        end

        // ---- run: wait for the run to finish (timeout = 2x the expected time)
        fork
            begin : waitrun
                wait (dut.finished === 1'b1);
                disable timeout;
            end
            begin : timeout
                #(64'd10 * NB * 250000);
                $display("  TIMEOUT: run did not finish");
                errors = errors + 1;
                disable waitrun;
            end
        join
        repeat (5) @(posedge clk);

        hp[0] = dut.hist_pred[0];  hp[1] = dut.hist_pred[1];  hp[2] = dut.hist_pred[2];
        hp[3] = dut.hist_pred[3];  hp[4] = dut.hist_pred[4];
        hl[0] = dut.hist_label[0]; hl[1] = dut.hist_label[1]; hl[2] = dut.hist_label[2];
        hl[3] = dut.hist_label[3]; hl[4] = dut.hist_label[4];
        $display("beats_done %0d (expect %0d), match_golden %0d (expect %0d), correct_label %0d (expect %0d)",
                 dut.beats_done, NB, dut.n_match, NB, dut.n_correct, `DEMO_EXPECT_CORRECT);
        $display("hist_pred  N,S,V,F,Q = %0d,%0d,%0d,%0d,%0d (expect %0d,%0d,%0d,%0d,%0d)",
                 hp[0], hp[1], hp[2], hp[3], hp[4], `DEMO_HIST_PRED_0, `DEMO_HIST_PRED_1,
                 `DEMO_HIST_PRED_2, `DEMO_HIST_PRED_3, `DEMO_HIST_PRED_4);
        $display("hist_label N,S,V,F,Q = %0d,%0d,%0d,%0d,%0d (expect %0d,%0d,%0d,%0d,%0d)",
                 hl[0], hl[1], hl[2], hl[3], hl[4], `DEMO_HIST_LABEL_0, `DEMO_HIST_LABEL_1,
                 `DEMO_HIST_LABEL_2, `DEMO_HIST_LABEL_3, `DEMO_HIST_LABEL_4);
        $display("cycles: network total %0d = %0d per beat (last beat %0d); whole run incl. loading %0d",
                 dut.total_cycles, dut.total_cycles / NB, dut.last_cycles, dut.run_cycles);
        $display("LEDs LD7..LD0 = %b  (LD0 finished, LD1 all-match, LD2 running, LD3 ROM non-zero, LD4 locked, LD5 correct-count OK, LD6 heartbeat, LD7 error)",
                 led);

        if (dut.beats_done !== NB)                  errors = errors + 1;
        if (dut.n_match    !== NB)                  errors = errors + 1;
        if (dut.n_correct  !== `DEMO_EXPECT_CORRECT) errors = errors + 1;
        if (hp[0] !== `DEMO_HIST_PRED_0 || hp[1] !== `DEMO_HIST_PRED_1 || hp[2] !== `DEMO_HIST_PRED_2 ||
            hp[3] !== `DEMO_HIST_PRED_3 || hp[4] !== `DEMO_HIST_PRED_4) errors = errors + 1;
        if (hl[0] !== `DEMO_HIST_LABEL_0 || hl[1] !== `DEMO_HIST_LABEL_1 || hl[2] !== `DEMO_HIST_LABEL_2 ||
            hl[3] !== `DEMO_HIST_LABEL_3 || hl[4] !== `DEMO_HIST_LABEL_4) errors = errors + 1;
        if (led[0] !== 1'b1 || led[1] !== 1'b1 || led[3] !== 1'b1 || led[5] !== 1'b1 || led[7] !== 1'b0) begin
            $display("  LED ERROR");
            errors = errors + 1;
        end
        $display("top_board: %0d beats, match_golden %0d/%0d, correct_label %0d (golden %0d), checks failed %0d -> %s",
                 dut.beats_done, dut.n_match, NB, dut.n_correct, `DEMO_EXPECT_CORRECT, errors,
                 (errors == 0) ? "PASS" : "FAIL");
        $finish;
    end
endmodule

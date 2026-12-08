// top_board.v - ZedBoard demo top level (HARDWARE_SPEC section 4, Option A).
//
//   on-chip ROM (NBEATS x 184 bytes, $readmemh) --> feeder FSM --> network_top (verified RTL)
//        --> class (argmax inside network_top) --> compare with true label and golden class
//        --> counters --> VIO probes (read over JTAG) + 8 LEDs
//
// Runs once automatically after the clock is stable; VIO "start" runs it again, VIO "reset"
// clears everything. No UART is used (the ZedBoard USB-UART is wired to the PS only).
//
// Clock: 100 MHz oscillator on pin Y9. In the board build (`BOARD_BUILD defined by
// vivado_pack/scripts/step1_synth.tcl) an MMCM makes the core clock:
//     core MHz = 1000 / (CLK_DIV_X8/8)   (VCO = 100 MHz x 10 = 1000 MHz)
//     CLK_DIV_X8 = 80 -> 100 MHz, 120 -> 66.7 MHz, 160 -> 50 MHz (= core clock period in ns x 8)
// so a slower clock can be chosen if timing (WNS) does not close. In simulation the MMCM
// and the VIO are left out and clk drives the core directly.
//
// LEDs: LD0 run finished          LD1 all NBEATS matched golden (the core claim)
//       LD2 running               LD3 ROM is not all zeros (catches a wrong $readmemh path)
//       LD4 clock locked          LD5 label-correct count == EXPECT_CORRECT
//       LD6 heartbeat (~1 Hz)     LD7 ERROR: finished and NOT all matched golden
`timescale 1ns/1ps
`include "demo_params.vh"
module top_board #(
    parameter        NBEATS         = `DEMO_NBEATS,
    parameter        PAR            = 4,
    parameter        CLK_DIV_X8     = 80,          // MMCM output divider x 8 (80 = 10.0)
    parameter        EXPECT_CORRECT = `DEMO_EXPECT_CORRECT,
    parameter        BEATS_FILE     = `DEMO_BEATS_FILE,
    parameter        META_FILE      = `DEMO_META_FILE,
    parameter        HB_BIT         = 26           // heartbeat = core clock / 2^(HB_BIT+1)
)(
    input  wire       clk,                          // 100 MHz, pin Y9
    output wire [7:0] led
);
    localparam INSZ = 184;
    localparam AW   = $clog2(NBEATS * INSZ);

    // ------------------------------------------------------------------ clock + reset
    wire cclk, locked;
    wire vio_rst, vio_start;
`ifdef BOARD_BUILD
    wire fb, clk0;
    MMCME2_BASE #(
        .CLKIN1_PERIOD(10.0), .CLKFBOUT_MULT_F(10.0), .DIVCLK_DIVIDE(1),
        .CLKOUT0_DIVIDE_F(CLK_DIV_X8 / 8.0)
    ) mmcm (
        .CLKIN1(clk), .CLKFBIN(fb), .CLKFBOUT(fb), .CLKOUT0(clk0), .LOCKED(locked),
        .PWRDWN(1'b0), .RST(1'b0),
        .CLKFBOUTB(), .CLKOUT0B(), .CLKOUT1(), .CLKOUT1B(), .CLKOUT2(), .CLKOUT2B(),
        .CLKOUT3(), .CLKOUT3B(), .CLKOUT4(), .CLKOUT5(), .CLKOUT6()
    );
    BUFG bufg_core (.I(clk0), .O(cclk));
`else
    assign cclk   = clk;
    assign locked = 1'b1;
`endif

    // reset: held while the MMCM is not locked or while VIO reset is 1, then a few cycles more
    reg [3:0] rst_sh = 4'hF;
    always @(posedge cclk or negedge locked)
        if (!locked) rst_sh <= 4'hF;
        else         rst_sh <= {rst_sh[2:0], vio_rst};
    wire rst = rst_sh[3];

    // VIO start: rising-edge detect
    reg start_q = 1'b0;
    always @(posedge cclk) start_q <= vio_start;
    wire start_req = vio_start & ~start_q;

    // ------------------------------------------------------------------ ROMs (BRAM)
    reg [7:0] beats_rom [0:NBEATS*INSZ-1];
    reg [7:0] meta_rom  [0:NBEATS-1];           // {2'b0, golden[2:0], label[2:0]}
    initial begin
        $readmemh(BEATS_FILE, beats_rom);
        $readmemh(META_FILE,  meta_rom);
    end
    reg [AW-1:0] rom_addr;
    reg [7:0]    rom_q;
    always @(posedge cclk) rom_q <= beats_rom[rom_addr];
    reg [15:0]   beat;
    reg [7:0]    meta_q;
    always @(posedge cclk) meta_q <= meta_rom[beat];

    // ------------------------------------------------------------------ the network
    reg        net_we, net_start;
    reg [7:0]  net_addr;
    wire       net_done, net_busy;
    wire [2:0] net_pred;
    wire [159:0] net_logits;
    wire [31:0]  net_cycles;
    network_top #(.PAR(PAR)) net (
        .clk(cclk), .rst(rst), .load_we(net_we), .load_addr(net_addr), .load_data(rom_q),
        .start(net_start), .done(net_done), .busy(net_busy), .pred(net_pred),
        .logits_flat(net_logits), .cycles(net_cycles));

    // ------------------------------------------------------------------ feeder FSM + counters
    localparam S_IDLE = 3'd0, S_LOAD = 3'd1, S_START = 3'd2, S_WAIT = 3'd3,
               S_CMP  = 3'd4, S_NEXT = 3'd5, S_DONE  = 3'd6;
    reg [2:0]  state;
    reg [8:0]  a;                    // byte index inside the beat, 0..INSZ (one extra for the read latency)
    reg        auto_go;              // run once after reset
    reg [15:0] beats_done, n_correct, n_match;
    reg [47:0] total_cycles;         // sum of network cycles over all beats (compute only)
    reg [47:0] run_cycles;           // wall-clock cycles of the whole run incl. loading
    reg [31:0] last_cycles;
    reg [15:0] hist_pred  [0:4];
    reg [15:0] hist_label [0:4];
    reg        rom_nonzero, running, finished;
    integer    c;

    wire [2:0] lab  = meta_q[2:0];
    wire [2:0] gold = meta_q[5:3];

    always @(posedge cclk) begin
        if (rst) begin
            state <= S_IDLE; auto_go <= 1'b1; net_we <= 1'b0; net_start <= 1'b0;
            beat <= 0; a <= 0; rom_addr <= 0; net_addr <= 0;
            beats_done <= 0; n_correct <= 0; n_match <= 0; total_cycles <= 0; run_cycles <= 0;
            last_cycles <= 0; rom_nonzero <= 1'b0; running <= 1'b0; finished <= 1'b0;
            for (c = 0; c < 5; c = c + 1) begin hist_pred[c] <= 0; hist_label[c] <= 0; end
        end else begin
            net_we    <= 1'b0;
            net_start <= 1'b0;
            if (running) run_cycles <= run_cycles + 1;
            case (state)
            S_IDLE: if (auto_go || start_req) begin
                auto_go <= 1'b0; running <= 1'b1; finished <= 1'b0;
                beat <= 0; a <= 0; rom_addr <= 0;
                beats_done <= 0; n_correct <= 0; n_match <= 0; total_cycles <= 0; run_cycles <= 0;
                for (c = 0; c < 5; c = c + 1) begin hist_pred[c] <= 0; hist_label[c] <= 0; end
                state <= S_LOAD;
            end
            S_LOAD: begin
                // Timing (one BRAM read stage + one registered write-enable stage):
                //   cycle with a=k : rom_addr = base+k
                //   next edge      : rom_q <= byte k,  net_we <= 1, net_addr <= k
                //   following edge : network writes load_data = rom_q = byte k at address k
                net_we   <= 1'b1;
                net_addr <= a[7:0];
                if (a != 0 && rom_q != 8'd0) rom_nonzero <= 1'b1;
                rom_addr <= rom_addr + 1;           // after the last byte it points at the next beat
                if (a == INSZ - 1) state <= S_START;
                else               a <= a + 1;
            end
            S_START: begin net_start <= 1'b1; state <= S_WAIT; end
            S_WAIT:  if (net_done) state <= S_CMP;
            S_CMP: begin                                   // pred/logits are stable after done
                beats_done   <= beats_done + 1;
                total_cycles <= total_cycles + net_cycles;
                last_cycles  <= net_cycles;
                if (net_pred == lab)  n_correct <= n_correct + 1;
                if (net_pred == gold) n_match   <= n_match + 1;
                hist_pred[net_pred] <= hist_pred[net_pred] + 1;
                hist_label[lab]     <= hist_label[lab] + 1;
                state <= S_NEXT;
            end
            S_NEXT: begin
                if (beat == NBEATS - 1) begin
                    running <= 1'b0; finished <= 1'b1; state <= S_DONE;
                end else begin
                    beat <= beat + 1; a <= 0;              // rom_addr already points at the next beat
                    state <= S_LOAD;
                end
            end
            S_DONE: if (start_req) begin
                state <= S_IDLE; auto_go <= 1'b1;
            end
            default: state <= S_IDLE;
            endcase
        end
    end

    // ------------------------------------------------------------------ outputs
    wire all_match  = finished && (n_match == NBEATS);
    wire correct_ok = finished && (n_correct == EXPECT_CORRECT);
    reg [HB_BIT:0] hb = 0;
    always @(posedge cclk) hb <= hb + 1;
    assign led = {finished && !all_match, hb[HB_BIT], correct_ok, locked,
                  rom_nonzero, running, all_match, finished};

    wire [7:0] status = {1'b0, finished && !all_match, correct_ok, locked,
                         rom_nonzero, running, all_match, finished};
    wire [79:0] hp = {hist_pred[4], hist_pred[3], hist_pred[2], hist_pred[1], hist_pred[0]};
    wire [79:0] hl = {hist_label[4], hist_label[3], hist_label[2], hist_label[1], hist_label[0]};

`ifdef BOARD_BUILD
    // VIO core: created by vivado_pack/scripts/step1_synth.tcl (module name vio_0)
    vio_0 vio (
        .clk(cclk),
        .probe_in0(beats_done),      // [15:0]  expect NBEATS
        .probe_in1(n_match),         // [15:0]  expect NBEATS  (hardware == golden)
        .probe_in2(n_correct),       // [15:0]  expect EXPECT_CORRECT
        .probe_in3(total_cycles),    // [47:0]  sum of network cycles
        .probe_in4(hp),              // [79:0]  predicted-class histogram, N in bits [15:0]
        .probe_in5(hl),              // [79:0]  true-label histogram
        .probe_in6(status),          // [7:0]   same meaning as the LEDs
        .probe_in7(last_cycles),     // [31:0]  cycles of the last beat
        .probe_out0(vio_rst),        // [0:0]   1 = hold in reset
        .probe_out1(vio_start)       // [0:0]   0 -> 1 = run again
    );
`else
    assign vio_rst   = 1'b0;
    assign vio_start = 1'b0;
`endif
endmodule

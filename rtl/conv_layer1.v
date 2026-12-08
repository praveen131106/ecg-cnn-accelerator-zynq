// conv_layer1.v
// First real CNN layer: 5-tap kernel, 1 input channel, 16 output
// channels. Sixteen copies of the verified mac_pe - one per output
// channel - each accumulating over the 5 kernel taps in time.
//
// Weight memory is a genuine 2D array. A single $readmemh on the
// existing conv1d_weights.mem fills it correctly because Verilog
// fills multi-dimensional memories with the LAST index fastest -
// exactly the k-major, channel-minor order the weights were already
// exported in. No re-export needed.

module conv_layer1 #(
    parameter DATA_W      = 8,
    parameter ACC_W       = 32,
    parameter BIAS_W      = 16,
    parameter IN_LEN      = 180,
    parameter OUT_LEN     = 176,   // IN_LEN - K + 1
    parameter N_CH        = 16,
    parameter K           = 5,
    parameter OUT_SHIFT   = 6,     // RIGHT-SHIFT AMOUNT = right_shift_amount in weights/layer1_shifts.txt (NOT output_shift)
    parameter WEIGHT_FILE = "conv1d_weights.mem",
    parameter BIAS_FILE   = "conv1d_bias.mem",
    parameter INPUT_FILE  = "test_beat_input.mem"
)(
    input  wire clk,
    input  wire rst_n,
    input  wire start,
    output reg  done,
    output reg  [N_CH*DATA_W-1:0] out_bus,   // 16 channels packed, 8 bits each
    output reg  out_valid,
    output reg  [7:0] out_pos                 // which output position (0..175)
);

    // ---- Memories, loaded once at start of simulation ----
    reg signed [DATA_W-1:0] w_mem   [0:K-1][0:N_CH-1];
    reg signed [BIAS_W-1:0] bias_mem[0:N_CH-1];
    reg signed [DATA_W-1:0] x_mem   [0:IN_LEN-1];

    initial begin
        $readmemh(WEIGHT_FILE, w_mem);
        $readmemh(BIAS_FILE, bias_mem);
        $readmemh(INPUT_FILE, x_mem);
    end

    // ---- Control registers ----
    reg [7:0] t;          // output position, 0..175
    reg [2:0] k;          // kernel tap, 0..4
    reg pe_valid, pe_clear;

    wire signed [DATA_W-1:0] x_sel = x_mem[t + k];
    wire signed [ACC_W-1:0]  pe_acc [0:N_CH-1];

    genvar c, c2;
    generate
        for (c = 0; c < N_CH; c = c + 1) begin : PE_BANK
            mac_pe #(.DATA_W(DATA_W), .ACC_W(ACC_W)) pe (
                .clk(clk), .rst_n(rst_n),
                .clear(pe_clear), .valid(pe_valid),
                .a(x_sel), .w(w_mem[k][c]),
                .acc(pe_acc[c])
            );
        end
    endgenerate

    // ---- Combinational requantize + ReLU + saturate, per channel ----
    wire signed [ACC_W-1:0]  with_bias [0:N_CH-1];
    wire signed [ACC_W-1:0]  relu_val  [0:N_CH-1];
    wire signed [ACC_W-1:0]  shifted   [0:N_CH-1];
    wire signed [DATA_W-1:0] req_out   [0:N_CH-1];

    generate
        for (c2 = 0; c2 < N_CH; c2 = c2 + 1) begin : REQ
            assign with_bias[c2] = pe_acc[c2] + bias_mem[c2];
            assign relu_val[c2]  = (with_bias[c2] < 0) ? 0 : with_bias[c2];
            assign shifted[c2]   = relu_val[c2] >>> OUT_SHIFT;
            assign req_out[c2]   = (shifted[c2] > 127) ? 8'sd127
                                   : shifted[c2][DATA_W-1:0];
        end
    endgenerate

    // ---- FSM ----
    localparam IDLE=0, ACCUM=1, REQUANT=2, ADVANCE=3, DONE=4;
    reg [2:0] state;
    integer ch;

    always @(posedge clk) begin
        if (!rst_n) begin
            state <= IDLE; t <= 0; k <= 0;
            pe_valid <= 0; pe_clear <= 0;
            done <= 0; out_valid <= 0; out_bus <= 0; out_pos <= 0;
        end else begin
            out_valid <= 0;
            case (state)
                IDLE: begin
                    if (start) begin
                        t <= 0; k <= 0;
                        pe_valid <= 1; pe_clear <= 1;   // k=0 starts a fresh sum
                        done <= 0;                      // clear previous run's done
                        state <= ACCUM;
                    end
                end

                ACCUM: begin
                    // one PE-accumulate cycle for the current k just
                    // happened this edge; decide the next one
                    if (k == K-1) begin
                        pe_valid <= 0;
                        state <= REQUANT;
                    end else begin
                        k <= k + 1;
                        pe_clear <= 0;   // only k=0 clears
                        pe_valid <= 1;
                    end
                end

                REQUANT: begin
                    // pe_acc[] now holds the complete 5-tap sum per channel
                    for (ch = 0; ch < N_CH; ch = ch + 1)
                        out_bus[(ch+1)*DATA_W-1 -: DATA_W] <= req_out[ch];
                    out_pos   <= t;
                    out_valid <= 1;
                    state     <= ADVANCE;
                end

                ADVANCE: begin
                    if (t == OUT_LEN-1) begin
                        state <= DONE;
                    end else begin
                        t <= t + 1;
                        k <= 0;
                        pe_clear <= 1;
                        pe_valid <= 1;
                        state <= ACCUM;
                    end
                end

                DONE: begin
                    done <= 1;
                    state <= IDLE;
                end
            endcase
        end
    end

endmodule

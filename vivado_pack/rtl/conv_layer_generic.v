// conv_layer_generic.v
// One generic INT8 layer engine for the whole network (HARDWARE_SPEC 2 and 5).
//
//   Conv1D  : K taps, CIN in-channels, COUT out-channels, LIN input length, valid padding, stride 1.
//   Dense   : the same engine with K=1, LIN=1, CIN = number of inputs (see dense_layer.v).
//             Dense weights (in,out) out-fastest have exactly the conv order (K,CIN,COUT).
//
// Arithmetic (must equal python/golden_model.py bit for bit):
//   acc  = sum over k,ci of (x[t+k][ci] * w[k][ci][co]) <<< lsh(ci)    (signed, 32 bit)
//   lsh(ci) = (ci < LSH_SPLIT) ? LSH_LO : LSH_HI                          (mixed input scales)
//   v    = acc + bias[co]                                                 (bias at accumulator scale)
//   RELU_REQ=1: out = min(max(v,0) >>> R_SHIFT, 127)   (ReLU, floor shift, saturate)
//   RELU_REQ=0: out = v                                (raw logits for the last layer)
//   POOL=1   : out[p][co] = max(out(t=2p), out(t=2p+1)); an odd last conv sample is dropped.
//
// Parallelism: PAR multipliers work on PAR neighbouring output channels at once. They share
// one input activation per cycle and read one PAR-wide weight word per cycle.
// Channels are processed in NG = ceil(COUT/PAR) groups; padded channels are never written.
//
// Memory interfaces (1-cycle latency, like a registered BRAM read):
//   in_addr  -> external input buffer, in_data must be  mem[in_addr]  registered on clk.
//   out_we/out_addr/out_data -> external output buffer. Address = p*COUT + co (channel fastest),
//   which for the last conv layer is also the flatten index t*32 + c.
//
// Loop order: p (output position) -> g (channel group) -> tt (pool pair) -> k -> ci.
// Cycles per (p,g,tt): K*CIN MAC cycles + 3; then PAR write cycles per (p,g).
`timescale 1ns/1ps
module conv_layer_generic #(
    parameter K         = 5,
    parameter CIN       = 16,
    parameter COUT      = 32,
    parameter LIN       = 88,
    parameter POOL      = 1,
    parameter RELU_REQ  = 1,
    parameter R_SHIFT   = 8,
    parameter LSH_SPLIT = 0,
    parameter LSH_LO    = 0,
    parameter LSH_HI    = 0,
    parameter PAR       = 1,
    parameter WFILE     = "weights/mem/conv1d_1_weights.mem",
    parameter BFILE     = "results/golden/mem/conv1d_1_bias32.mem",
    // derived (do not override)
    parameter LCONV     = LIN - K + 1,
    parameter LOUT      = POOL ? (LCONV / 2) : LCONV,
    parameter AW_IN     = (LIN * CIN > 1) ? $clog2(LIN * CIN) : 1,
    parameter AW_OUT    = (LOUT * COUT > 1) ? $clog2(LOUT * COUT) : 1
)(
    input  wire                     clk,
    input  wire                     rst,
    input  wire                     start,
    output reg                      busy,
    output reg                      done,        // 1-cycle pulse after the last write
    output wire [AW_IN-1:0]         in_addr,
    input  wire signed [7:0]        in_data,
    output reg                      out_we,
    output reg  [AW_OUT-1:0]        out_addr,
    output reg  signed [31:0]       out_data
);
    localparam NG    = (COUT + PAR - 1) / PAR;
    localparam NW    = K * CIN * COUT;
    localparam DEPTH = K * CIN * NG;

    // ---------------- weight ROMs: one per lane, each loaded directly by $readmemh ----------------
    // Lane jj multiplies output channel co = g*PAR + jj, whose weight is wflat[(k*CIN + ci)*COUT + co].
    // Every lane has its OWN copy of the frozen flat weight file and does one registered read per
    // cycle at a computed address. (The earlier version packed the weights into a PAR-wide ROM with
    // an initial-block copy loop; Vivado 2023.2 ignored that loop [Synth 8-311], leaving the ROM
    // undriven. A plain $readmemh + synchronous read is the pattern Vivado infers as a ROM.)
    // Cost: weight storage is PAR copies. Cycle count is unchanged.
    localparam AW_W = (NW > 1) ? $clog2(NW) : 1;
    reg signed [31:0] bmem [0:COUT-1];
    initial $readmemh(BFILE, bmem);

    // ---------------- counters and state ----------------
    localparam S_IDLE = 3'd0, S_INIT = 3'd1, S_MAC = 3'd2, S_DRAIN = 3'd3,
               S_FIN  = 3'd4, S_WR   = 3'd5, S_DONE = 3'd6;
    reg [2:0]  state;
    reg [15:0] p, g, k, ci, j;
    reg        tt;

    wire [31:0] t_pos  = POOL ? (2 * p + tt) : p;
    wire [31:0] in_a   = (t_pos + k) * CIN + ci;
    wire [31:0] kc_a   = (k * CIN + ci) * COUT;
    assign in_addr = in_a[AW_IN-1:0];

    wire [8*PAR-1:0] wword;                // registered weight reads, aligned with in_data
    genvar gl;
    generate
        for (gl = 0; gl < PAR; gl = gl + 1) begin : lane
            reg  [7:0]  wl [0:NW-1];
            initial $readmemh(WFILE, wl);
            wire [31:0] co_l = g * PAR + gl;
            wire [31:0] wa_l = kc_a + co_l;
            reg  [7:0]  q;
            reg         ok;                // channel exists (padded channels of the last group read 0)
            always @(posedge clk) begin
                q  <= wl[wa_l[AW_W-1:0]];
                ok <= (co_l < COUT);
            end
            assign wword[8*gl +: 8] = ok ? q : 8'd0;
        end
    endgenerate

    reg               v1;                  // "in_data / wword are valid this cycle"
    reg [4:0]         lsh1;
    reg signed [31:0] acc  [0:PAR-1];
    reg signed [31:0] hold [0:PAR-1];      // first result of a pool pair

    // ---------------- requantize: ReLU -> floor shift -> saturate ----------------
    function signed [31:0] rq;
        input signed [31:0] a;
        reg   signed [31:0] s;
        begin
            if (a <= 0) rq = 0;
            else begin
                s  = a >>> R_SHIFT;
                rq = (s > 127) ? 32'sd127 : s;
            end
        end
    endfunction

    integer jj, co;
    reg signed [15:0] prod;
    reg signed [31:0] pext, bias_v, v0, va, r0, r1;

    always @(posedge clk) begin
        if (rst) begin
            state <= S_IDLE; busy <= 1'b0; done <= 1'b0; out_we <= 1'b0; v1 <= 1'b0;
            p <= 0; g <= 0; k <= 0; ci <= 0; j <= 0; tt <= 1'b0;
        end else begin
            done   <= 1'b0;
            out_we <= 1'b0;
            v1     <= 1'b0;

            // pipeline stage B: multiply-accumulate on the data read last cycle
            if (v1)
                for (jj = 0; jj < PAR; jj = jj + 1) begin
                    prod    = $signed(in_data) * $signed(wword[8*jj +: 8]);   // part-select is unsigned: $signed is required
                    pext    = prod;                                           // sign-extend 16 -> 32
                    acc[jj] <= acc[jj] + (pext <<< lsh1);
                end

            case (state)
            S_IDLE: if (start) begin
                busy <= 1'b1; p <= 0; g <= 0; tt <= 1'b0; state <= S_INIT;
            end
            S_INIT: begin
                for (jj = 0; jj < PAR; jj = jj + 1) acc[jj] <= 0;
                k <= 0; ci <= 0; state <= S_MAC;
            end
            S_MAC: begin                                   // pipeline stage A: issue addresses
                v1   <= 1'b1;
                lsh1 <= (ci < LSH_SPLIT) ? LSH_LO : LSH_HI;
                if (ci == CIN - 1) begin
                    ci <= 0;
                    if (k == K - 1) state <= S_DRAIN;
                    else            k <= k + 1;
                end else ci <= ci + 1;
            end
            S_DRAIN: state <= S_FIN;                       // last MAC lands at the end of this cycle
            S_FIN: begin
                if (POOL && !tt) begin
                    for (jj = 0; jj < PAR; jj = jj + 1) hold[jj] <= acc[jj];
                    tt <= 1'b1; state <= S_INIT;
                end else begin
                    j <= 0; state <= S_WR;
                end
            end
            S_WR: begin
                co = g * PAR + j;
                if (co < COUT) begin
                    bias_v = bmem[co];
                    va     = acc[j] + bias_v;
                    if (RELU_REQ) begin
                        r1 = rq(va);
                        if (POOL) begin
                            v0 = hold[j] + bias_v;
                            r0 = rq(v0);
                            out_data <= (r0 > r1) ? r0 : r1;
                        end else out_data <= r1;
                    end else out_data <= va;
                    out_we   <= 1'b1;
                    out_addr <= p * COUT + co;
                end
                if (j == PAR - 1) begin
                    j <= 0; tt <= 1'b0;
                    if (g == NG - 1) begin
                        g <= 0;
                        if (p == LOUT - 1) state <= S_DONE;
                        else begin p <= p + 1; state <= S_INIT; end
                    end else begin
                        g <= g + 1; state <= S_INIT;
                    end
                end else j <= j + 1;
            end
            S_DONE: begin
                busy <= 1'b0; done <= 1'b1; state <= S_IDLE;
            end
            default: state <= S_IDLE;
            endcase
        end
    end
endmodule

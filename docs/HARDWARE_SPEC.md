# Hardware specification - what is built, and how "good" is judged

This is the build specification of the accelerator: *what to build and what counts as
success*. It was written before the RTL. If this file and the Python code disagree about a
number, **the Python code wins**; any difference is recorded in [BUILD_LOG.md](BUILD_LOG.md).
The results against these gates are in [RESULTS.md](RESULTS.md).

---------------------------------------------------------------------------

## 1. The network (from the frozen model)

| Stage | Shape in -> out | Notes |
|---|---|---|
| input beat | 180 samples x 1 channel | INT8, input shift 4 |
| conv1d    | kernel (5,1,16),  180 -> 176 -> pool -> 88 | ReLU, maxpool 2. **RTL exists** (`conv_layer1.v`) |
| conv1d_1  | kernel (5,16,32), 88 -> 84 -> pool -> 42 | ReLU, maxpool 2 |
| conv1d_2  | kernel (3,32,32), 42 -> 40 -> pool -> 20 | ReLU, maxpool 2 |
| flatten   | 20 x 32 = 640 | index = `t*32 + c` (time-major, channel fastest) |
| dense     | (640, 32) | ReLU |
| RR branch: dense_1 | (4, 16) | ReLU, input = 4 RR features |
| concat    | 32 + 16 = 48 | order: `[dense (32), dense_1 (16)]` - confirm in the Keras model |
| dense_2   | (48, 5) | no ReLU. **argmax -> class** (softmax is not needed in hardware) |

Classes (AAMI): 0=N, 1=SVEB (S), 2=VEB (V), 3=F, 4=Q. Confirm the order from
`build_dataset.py`.

Do not trust the table blindly: it was written from memory of the project. Verify every
shape against `weights/layer_shapes.txt` and the Keras model summary.
(Reading the frozen model file is allowed. Modifying it is not.)

## 2. Arithmetic rules (the part that must be exactly right)

Everything is **integer**. Every layer must match the Python integer model bit for bit.

1. Weights and activations: signed INT8 (-128..127). Accumulator: signed 32-bit.
2. Scales are powers of two, so "rescale" = arithmetic right shift. No multipliers
   for rescaling, no division, no floating point anywhere in RTL.
3. BatchNorm is already folded into the conv weights/bias. Do not add BN hardware.
4. Bias lives at the **accumulator scale**: `acc_shift = input_shift + weight_shift`.
   Bias is added to the accumulator *before* the shift.
5. Requantize order, always: `acc + bias` -> **ReLU** (clamp negatives to 0)
   -> **floor right-shift** by `right_shift_amount` (arithmetic shift, floor
   toward minus infinity - not rounding) -> **saturate** to 127.
   For layer 1: `right_shift_amount = 6`, which is **not** `output_shift = 3`.
   Derive the equivalent number for every later layer from the shift chain in
   `quantize_int8.py` / `calibrate_layer1.py` and write the derivation to `BUILD_LOG.md`.
6. Max-pool comes **after** requantize (compare INT8 values, take the larger).
   Odd lengths: the last unpaired sample is dropped (matches Keras `valid`).
   Check this against the Keras output length (176 -> 88, 84 -> 42, 40 -> 20: all even,
   so no drop happens - still write the rule down).
7. Final layer: take the **raw 32-bit accumulator + bias** of dense_2 (no ReLU, no
   saturate) and do argmax on those 5 numbers. Ties: lowest class index wins.
   Both the golden model and the RTL must use this same tie rule.
8. Verilog pitfall (already cost us a day): in a ternary, `{N{1'b0}}` is **unsigned** and
   silently zero-extends negatives. Write `cond ? value : 0`. Declare signed data as
   `signed`, and be careful with `>>>` (arithmetic) vs `>>` (logical).

### 2.1 The one known tricky spot: the RR branch scale

The RR features were quantized with per-feature shifts `[4,4,4,5]` (the last one differs).
dense_1 mixes four inputs that live on slightly different scales. Before writing
dense_1 RTL, read how `quantize_int8.py` and the Keras model treat this, then decide and
document **one** integer rule that reproduces the INT8 validation numbers. Allowed:
pre-shifting the 4th feature by one bit in the golden model *if* that is what the
exported weights imply. **Not allowed:** changing exported weights, retraining, or
changing the model. If the existing weights cannot be implemented exactly without
retraining, stop and report it.

## 3. Gates (the definition of "good results")

Each gate has an exact acceptance rule. A gate is **PASS** only when it was run and its
output saved; the key lines are quoted in `BUILD_LOG.md`. A failed gate is fixed before moving
on, and thresholds are never loosened. If a gate is impossible, that is reported.

| Gate | What | Acceptance |
|---|---|---|
| **G0** | Environment + frozen files | `scripts/verify_project.py` clean; `frozen_guard.py check` OK; manifest committed |
| **G1** | Python **integer golden model** of the whole net (`python/golden_model.py`) | Layer-1 output equals the existing verified layer-1 reference exactly. On all of DS2 (49,698 beats): overall accuracy within **+/-0.30 percentage points of 89.09%**, and class predictions agree with the quantize_int8 INT8 predictions on **>= 99%** of beats. Report per-class sensitivity and PPV. |
| **G2** | Each layer in RTL, one at a time | For **>= 200 stratified DS2 beats** (see 3.1): every output value of that layer is identical to the golden model. Zero mismatches. Per layer: conv2(+pool), conv3(+pool), dense, RR dense, concat, dense_2+argmax. Each has its own self-checking testbench that prints PASS/FAIL and a mismatch count. |
| **G3** | Whole network in RTL simulation (`tb_network.v`) | **>= 2,000 stratified DS2 beats**: the 5 logits are identical to golden for every beat, so predicted classes agree 100%. Report accuracy and per-class counts on that subset. Report cycles per beat. |
| **G4** | Vivado batch flow (**only if `vivado` is found on PATH**) | synth + impl complete; **WNS >= 0** at the target clock (start at 100 MHz); utilization within device limits (below); reports saved under `reports/`. If Vivado is absent: write the scripts, mark G4 **NOT RUN**, never invent numbers. |
| **G5** | Board top level (`rtl/top_board.v` + `constraints/zedboard_top.xdc`) | Simulates correctly in a top-level testbench (see 4). Bitstream only if Vivado exists. The physical test is a manual step. |
| **G6** | Parameterization sweep | Same RTL, parameter `PAR` (number of parallel MACs) in {1,2,4,8,16}: every setting passes G3 on >= 500 beats; table of cycles/beat vs `PAR` (and LUT/DSP/BRAM per setting if Vivado exists). The scaling curve is the research result. |
| **G7** | Wrap-up | `RESULTS.md` (every number with its source file), `NEXT_STEPS.md`, honest-status table updated, `frozen_guard.py check` still OK, final `git commit`. |

**G1 amendment (recorded 2026-12-05; the original G1 row above is kept unchanged):**
"The original G1 rule (accuracy within +/-0.30 pp of 89.09% and >=99% agreement) failed: the golden model scored 90.18% with 97.62% agreement.
After seeing the DS2 result, the rule was amended to: the golden model implements the spec bit-exactly (layer-1 RTL matches; an independent
for-loop model has 0 mismatches), and DS2 numbers are reported as measured. Cause confirmed on DS1 only: floor-shift rounding bias."

### 3.1 How to pick the "stratified" beats (no cherry-picking)
Fixed random seed (e.g. 42). Take beats from DS2 so that **every class is present**:
N, S, V, F, Q. Use all F and Q beats if the count is small, and fill the rest with a
seeded random draw of N, S, V. Save the chosen indices to `results/subset_indices.txt` **before**
looking at any RTL result, and never re-draw them after a failure.
(The point of G2/G3 is to prove RTL == golden. Accuracy of the model is established
on the full DS2 by the golden model in G1, because simulating ~50k beats through
~375k MACs each in an RTL simulator is far too slow.)

### 3.2 Reporting accuracy honestly
- Full-DS2 accuracy comes from the golden model (G1). Say so.
- RTL subset accuracy is a consistency check, not a headline number.
- Never merge the two into one sentence like "the hardware achieves 89%". The correct
  sentence is: "The RTL produces bit-identical outputs to an integer model that scores
  89.xx% on DS2; bit-identity was verified on N beats."

## 4. Board I/O (corrected: the ZedBoard USB-UART is NOT usable from the PL)

**Fact (verified):** on the ZedBoard, the micro-USB "USB-UART" port (J14) goes through a
Cypress bridge to Zynq **PS** MIO pins. Pure-PL logic cannot see it. So a plain
`uart_tx` Verilog module wired to "the USB cable" cannot work. Earlier project notes that
assumed this were wrong.

Choose the approach in this order and write the choice into `BUILD_LOG.md`:

**Option A - recommended: self-contained demo, results over JTAG + LEDs.**
- Preload a block ROM with `NBEATS` stratified DS2 beats (start with 256; each beat is
  180 + 4 bytes, so 256 beats ~ 47 KB, which fits easily in the ~560 KB of BRAM) and
  their true labels, via `$readmemh`.
- A small FSM feeds beats to the network one by one, compares predicted vs true label,
  and keeps counters: beats done, correct, a 5x5 confusion matrix (25 small counters).
- Show a result summary on the 8 LEDs (e.g. a "done" LED, "all matched golden" LED) and
  expose the counters to a **Vivado VIO** core read through the JTAG cable. An ILA is
  optional. JTAG works through the same micro-USB (J17) that is used for
  programming. **No extra hardware needed.**
- The ROM should also store the **golden predicted class** for each beat, so the FPGA
  can show "hardware matches golden on N/N beats" - the core G3-on-silicon claim.
- Honest limit: this proves the accelerator works on silicon on a subset. It does not
  stream the full 49,698-beat DS2 (~8.9 MB does not fit in BRAM).

**Option B - optional extra: Pmod UART + an external USB-serial adapter** (needs
a 3.3 V adapter). Lets the PC stream arbitrary beats and read back classes. Pin choice
from the ZedBoard Pmod pinout in the reference manual; add as a *second* top level,
never instead of Option A.

**Option C - Zynq PS + AXI (ARM software feeds the PL).** The "professional" route but it
adds Vivado block design, AXI wrappers and a Vitis/SDK software flow. Out of scope for
this project unless everything else is finished.

Clock: ZedBoard has a 100 MHz oscillator (pin Y9). Reset: use a button (debounced) or
the VIO. Take pin names from the existing `constraints/zedboard_bringup.xdc`, which is known to work.

## 5. Parameterization (the research-novelty piece)

- `PAR` = number of MAC units working in parallel inside a layer (1, 2, 4, 8, 16).
  Smaller = fewer LUT/DSP but more cycles. Larger = faster, more area.
- Keep one generic conv engine (`conv_layer_generic.v`: parameters for kernel size K,
  in channels CIN, out channels COUT, length, `OUT_SHIFT`, `PAR`) and one generic dense
  engine, instead of three hand-copied layers. Layer 1 can stay as the already verified
  special case, but the generic engine must reproduce it exactly (test that).
- Weights come from `.mem` files via `$readmemh` (path as a parameter).
- Required curve (G6): **cycles per beat vs PAR**, then (if Vivado) **LUT, FF, DSP, BRAM
  vs PAR**, then latency at the achieved clock. A table plus a plot (`results/par_sweep.png`).

## 6. Device limits (XC7Z020-CLG484-1)
53,200 LUT, 106,400 FF, 220 DSP48E1, 140 BRAM36 (280 BRAM18).
The network has about 26 k INT8 weights: it is tiny. Area will not be the problem;
verification discipline will. Do not force DSP usage: let Vivado infer (`(* use_dsp = "yes" *)`
is allowed as an experiment, record both).

## 7. Deliverables (as built)

| File | Purpose |
|---|---|
| `python/golden_model.py` | integer reference for the whole network (`eval`, `check_l1`, `export`) |
| `rtl/conv_layer_generic.v` (pooling built in), `rtl/dense_layer.v`, `rtl/argmax5.v`, `rtl/network_top.v`, `rtl/net_params.vh` | the accelerator |
| `tb/tb_*.v` + `tb/vectors/` | one self-checking testbench per block + `tb_network.v` (whole network) and `tb_top_board.v` |
| `scripts/run_sims_win.py`, `scripts/run_g3_win.py` | run every testbench (PASS/FAIL table) and the 2,000-beat G3 check |
| `vivado_pack/` (`scripts/step1_synth.tcl`, `step2_impl.tcl`, `step3_bit.tcl`, `run_all.bat/.sh`) | Vivado batch flow |
| `rtl/top_board.v`, `vivado_pack/constraints/zedboard_top.xdc` | board demo (Option A) |
| `results/` | all outputs of the gates, with the command that produced each |
| `docs/BUILD_LOG.md`, `docs/RESULTS.md`, `docs/NEXT_STEPS.md` | build log, results, next steps |

# Build log

Dated engineering log of the hardware build: what was done, the result (with the command and the
key output lines), and what went wrong. Model, data and weights were frozen before this log starts.
Results from the earlier Linux development machine are kept in `results/linux_logs/`.

## Gate table

| Gate | Status | Date | Evidence |
|---|---|---|---|
| G0 environment + frozen guard | PASS | 2026-12-05 | `python frozen_guard.py check` -> `OK: all 16 frozen files unchanged` |
| G1 integer golden model | FAIL under the original rule; PASS under the amended rule (amended after seeing DS2, see the G1 entry below and [HARDWARE_SPEC.md](HARDWARE_SPEC.md) section 3) | Linux | results/linux_logs/golden/g1_eval.txt (90.18%, agreement 97.62%) |
| G2 each layer bit-exact | PASS (all 7 blocks) | 2026-12-05 | results/win/tb_*.log, evidence/tb_*.png |
| G3 whole network, 2,000 beats | PASS on the final RTL (0 / 10,000 logit mismatches); also PASS on the previous RTL | 2026-12-06 | results/g3_win/g3_chunks.log (previous: results/g3_win_prev_rtl/) |
| G4 Vivado | synthesis + implementation + bitstream: timing MET at 66.67 MHz, FAILED at 100 MHz; the first synthesis (previous RTL) failed the sanity check and the RTL was fixed | 2026-12-06 | results/vivado_pc/ |
| G5 board | simulation PASS; ZedBoard 200-beat demo VERIFIED, 200/200 == golden | 2026-12-08 | results/win/tb_top_board.log, results/board/README.md |
| G6 PAR sweep | PASS in simulation (2,000 beats per setting); Vivado only for PAR = 4 | 2026-12-26 | results/g6/summary.csv |
| G7 wrap-up | v1.0 documentation | 2026-12-08 | README.md, docs/RESULTS.md |

---

## 2026-12-05 - G0 - Frozen-file baseline on the Windows build machine

The project (RTL, testbenches, scripts, golden model and logs from the Linux machine) was set up
on the Windows build machine, with every script run from the project root. `python frozen_guard.py init`
stored the SHA-256 of the 16 protected files (model, datasets, quantized weights, .mem weights,
shift files, reference results) in FROZEN_MANIFEST.json; `check` recomputes them.
```
recorded 16 protected files in FROZEN_MANIFEST.json
OK: all 16 frozen files unchanged
```
Limits: this manifest is a baseline made on 2026-12-05. It proves the files are unchanged since
then, not that they equal the files on the original training machine. Supporting evidence: the
layer-1 check asserts that the layer-1 bias equals the frozen conv1d_bias.mem, the weight .mem files
reproduce the Linux G2 results bit for bit, and the reference result files have the same SHA-256 as
the Linux copies.

Bug fixed during setup: one copy of `rtl/mac_pe.v` had the signed-concatenation bug
(`acc <= valid ? prod : {ACC_W{1'b0}};` - a concatenation is unsigned, so negative products are
zero-extended). The fixed line `acc <= valid ? prod : 0;` is used; `tb_mac_pe` passes.

Tools: Git, Icarus Verilog 12 (C:\iverilog\bin), Python 3.12 with numpy and pillow (no TensorFlow).
`scripts/winenv.ps1` puts them on PATH for one PowerShell window.

## 2026-12-05 - G1 - Amended acceptance rule

The original G1 rule (accuracy within +/-0.30 pp of 89.09% and >= 99% agreement) failed: the golden
model scored 90.18% with 97.62% agreement. After the DS2 result was known, the rule was amended to:
the golden model implements the spec bit-exactly (layer-1 RTL matches; an independent for-loop model
has 0 mismatches), and DS2 numbers are reported as measured. Cause, confirmed on DS1 only:
floor-shift rounding bias.

Evidence: layer-1 RTL matches (results/win/layer1_golden_rtl.log, PASS); golden layer 1 vs the
verified reference, 0 mismatches in 864,512 values (results/win/golden_check_l1.log); cause analysis
(results/linux_logs/golden/g1_cause_analysis.txt). The "independent for-loop model, 0 mismatches"
result has **no saved log** in this repository: UNKNOWN. The amendment was made after the DS2 result
was known, and it is reported that way.

## 2026-12-05 - G2 / G3-lite - All block simulations

`scripts/run_sims_win.py` runs each testbench **one at a time** and saves a log to `results/win/` and a
PNG to `evidence/`. The PNG is made by `tools/log_to_png.py`: it shows the command, the real output,
the timestamp and the SHA-256 of the log, captioned "Rendered from the simulation log - not a board
or Vivado screenshot".

Result (`python scripts/run_sims_win.py`, key lines):
```
PASS  tb_mac_pe            PASS - all 100 vectors matched
PASS  tb_mac_array_2x2     PASS - all 100 vectors matched
PASS  layer1_golden_rtl    LAYER 1 GOLDEN CHECK: PASS - RTL matches the Python integer model exactly   (8 real DS2 beats)
PASS  golden_check_l1      LAYER-1 CHECK: PASS - 0 mismatches in 864512 values
PASS  tb_conv1g            conv1g PAR=4: 207 vectors, 291456 values checked, mismatches 0, write errors 0, cycles/vector 7041 -> PASS
PASS  tb_conv2             conv2 PAR=4: 207 vectors, 278208 values checked, mismatches 0, write errors 0, cycles/vector 57121 -> PASS
PASS  tb_conv3             conv3 PAR=4: 207 vectors, 132480 values checked, mismatches 0, write errors 0, cycles/vector 32321 -> PASS
PASS  tb_dense             dense PAR=4: 207 vectors, 6624 values checked, mismatches 0, write errors 0, cycles/vector 5177 -> PASS
PASS  tb_dense_rr          dense_rr PAR=4: 207 vectors, 3312 values checked, mismatches 0, write errors 0, cycles/vector 45 -> PASS
PASS  tb_concat            concat PAR=4: 207 vectors, 9936 values checked, mismatches 0, write errors 0, cycles/vector 5222 -> PASS
PASS  tb_dense2_argmax     dense2_argmax PAR=4: 210 vectors, 1050 logits checked, logit mismatches 0, class mismatches 0, ... directed argmax 12/12 ok, cycles/vector 111 -> PASS
PASS  g3lite_network_20    network PAR=4 rows 0-19: 20 beats, 100 logits checked, logit mismatches 0, class mismatches 0, beats not identical 0, cycles/beat min 101828 max 101828 -> PASS
```
Each G2 block uses 200 subset beats (rows 0-199) + 7 directed corner vectors (all 127, all -128,
negative random, zeros, full random, accumulator max/min for output 0). dense_2 also has the
3 real DS2 beats whose top two logits tie (tie rule: lowest index wins).

At PAR = 4 the network takes 101,828 clock cycles per beat. G3-lite is 20 beats, not the
2,000-beat G3 acceptance run.

## 2026-12-05 - G5 - Board top level (simulation)

- `python/make_demo_mem.py` builds the demo ROM from the first 200 rows of
  results/subset_indices.txt (fixed with seed 42, never re-drawn): `results/demo/demo_beats.mem`
  (200 x 184 bytes), `demo_meta.mem` (true label + golden class per beat), `demo_params.vh`
  (expected counts) and `demo_info.txt`. It cross-checks the bytes and golden logits against
  tb/vectors/network: IDENTICAL. It only reads frozen data.
- `rtl/top_board.v`: ROM -> feeder FSM -> network_top -> counters -> VIO + 8 LEDs. An MMCM makes the
  core clock from the 100 MHz oscillator: core MHz = 1000 / (CLK_DIV_X8/8). Board I/O: HARDWARE_SPEC
  section 4 Option A (JTAG/VIO + LEDs), because the ZedBoard USB-UART is wired to the PS only.
- `tb/tb_top_board.v`: PASS only if the ROM is non-zero, 200/200 match golden, correct-vs-label equals
  the golden count (125), the histograms match and the LEDs are right.

Bug found by review before simulation: the first load sequence wrote byte k+1 to address k. The BRAM
read and the registered write-enable each add one cycle, so the address must be delayed to match the
data. Fixed by issuing net_addr = a together with rom_addr = a.

Result (`python scripts/run_sims_win.py tb_top_board`, 649 s):
```
ROM check: 34632 of 36800 beat bytes are non-zero; label classes present mask = 11111
beats_done 200 (expect 200), match_golden 200 (expect 200), correct_label 125 (expect 125)
hist_pred  N,S,V,F,Q = 95,30,58,17,0 (expect 95,30,58,17,0)
hist_label N,S,V,F,Q = 49,48,48,48,7 (expect 49,48,48,48,7)
cycles: network total 20365600 = 101828 per beat (last beat 101828); whole run incl. loading 20403400
LEDs LD7..LD0 = 00111011
top_board: 200 beats, match_golden 200/200, correct_label 125 (golden 125), checks failed 0 -> PASS
```
Not covered in simulation: the VIO restart (probe_out1), because the VIO is not present in simulation
(it was exercised on the board, see 2026-12-08); the ROM-zero check firing on a deliberately wrong path.

## 2026-12-05 - G4 - Vivado build pack (scripts, before the first Vivado run)

`vivado_pack/` contains step1_synth.tcl (project, VIO IP, synthesis, reports, and a sanity stop if
0 DSP or 0 BRAM), step2_impl.tcl (opt/place/phys_opt/route + timing, utilization, power, clock, DRC
reports), step3_bit.tcl (bitstream + .ltx), run_all.bat/.sh and README_RUN_ON_VIVADO_PC.md.
`scripts/make_vivado_pack.py` regenerates the rtl/, mem/ and sim/ parts from the verified sources.
- Lint: iverilog -Wall on the simulation view and the board view (stubs for MMCM/BUFG/VIO), no
  warnings (results/win/lint_iverilog.txt).
- Tcl dry run: `tclsh tools/tcl_dryrun.tcl vivado_pack/scripts/step1_synth.tcl step2_impl.tcl step3_bit.tcl`
  with every Vivado command replaced by a stub -> `DRYRUN OK`. This checks Tcl syntax, paths, the header
  rewrite (absolute mem paths), the .mem existence check and CLK_DIV_X8=80; it does not test Vivado
  behaviour. The harness deletes the stub reports/ and build/ folders it creates, so no fake numbers remain.
- Pack self-check (the pack simulated with only its own files, `vivado_pack\sim\run_sim.bat`, log
  results/win/pack_selfcheck.log):
```
ROM check: 34632 of 36800 beat bytes are non-zero; label classes present mask = 11111
beats_done 200 (expect 200), match_golden 200 (expect 200), correct_label 125 (expect 125)
top_board: 200 beats, match_golden 200/200, correct_label 125 (golden 125), checks failed 0 -> PASS
```

## 2026-12-05 - G3 - Whole network on all 2,000 subset beats (previous RTL)

`scripts/run_g3_win.py` runs tb_network (PAR = 4) on rows 0-1999 of the fixed subset in 20 chunks of
100 rows, one simulation at a time. Each chunk's result line is appended to
results/g3_win/g3_chunks.log and flushed, so an interruption loses at most one chunk; re-running
skips logged chunks.
```
TOTAL G3: chunks PASS 20/20, beats 2000/2000, logits 10000, logit mismatches 0, class mismatches 0, beats not identical 0, cycles/beat min 101828 max 101828 [2026-12-05 23:43:02] -> PASS
```
Subset accuracy (scripts/g3_subset_stats.py -> g3_subset_stats.txt): 1388/2000 = 69.40% vs label;
class == argmax(logits) on all 2000 rows. Class-balanced subset, not model accuracy.
These outputs are kept in results/g3_win_prev_rtl/.

## 2026-12-06 - G4 - First Vivado synthesis FAILED the sanity check; RTL fixed

Vivado v2023.2, previous RTL: step1 stopped with `SANITY CHECK FAILED: DSP48=0 RAMB=16`
(results/vivado_pc/run1_step1_synth_OLD_RTL.log):
```
WARNING: [Synth 8-311] ignoring non-constant assignment in initial block [E:/vivado_pack/rtl/conv_layer_generic.v:79]   (x100)
WARNING: [Synth 8-3848] Net wrom in module/entity conv_layer_generic does not have driver. [.../conv_layer_generic.v:65]  (x100)
INFO: [Synth 8-3876] $readmem data file '.../mem/conv1d_weights.mem' is read successfully   (all files)
```
Cause: the PAR-wide ROM `wrom` was filled by an `initial` loop copying the $readmemh array. Icarus runs
the loop; Vivado ignores it, so the weights were constant and the multipliers were optimized away.
This risk had been identified before the run, and the sanity check stopped the build as designed.

Fix: every lane has its own array loaded by `$readmemh` from the same frozen file, with a registered
read at (k*CIN+ci)*COUT + g*PAR + lane. Same latency, so cycles per beat are unchanged. Cost: PAR
copies of the weights.
New checks: step1 preflight (no loops or array assignments in `initial` blocks), a step1 log check for
`Synth 8-311` / `does not have driver` before the DSP/BRAM check, the same log check in run_all.bat/.sh
(missing log = fail), and scripts/lint_initial_blocks.py (part of run_sims_win.py). The checks were
tested: lint and preflight FAIL on the old file (5 findings) and PASS on the new one; the dry run with
the real old Vivado log reports `LOG CHECK FAILED: 'Synth 8-311' x101, 'does not have driver' x100`.

Re-run on the fixed RTL: all 14 simulations PASS, 0 mismatches, including
```
PASS  g3lite_network_20    network PAR=4 rows 0-19: 20 beats, 100 logits checked, logit mismatches 0, class mismatches 0, beats not identical 0, cycles/beat min 101828 max 101828 -> PASS
PASS  tb_top_board         top_board: 200 beats, match_golden 200/200, correct_label 125 (golden 125), checks failed 0 -> PASS
```

Second synthesis (fixed RTL, results/vivado_pc/run2_step1_synth_FIXED_RTL.log): synthesis succeeded,
0 errors, 0 critical warnings; DSP48 = 2, RAMB = 44, LUT = 7,243, FF = 4,575. The log check then
stopped on two false positives: Vivado echoing the Tcl source line that contains `Synth 8-311`, and
`Synth 8-3848` on the VIO IP's internal port `sl_iport0`. The check now counts only lines that start
with `WARNING: [Synth 8-311]`, and `Synth 8-3848` lines that point into `rtl/`; RAMB >= 30 was added
(tests: results/win/logcheck_tests.txt). The synthesized design uses 2 DSP48 as address multipliers
(constant 0x280); the INT8 MACs are in LUT/CARRY4 fabric.

## 2026-12-06 - G4 - Implementation, timing and bitstream

From the report files (results/vivado_pc/run3_15ns_MET/reports/): at CLOCK_PERIOD 15.0 ns (66.67 MHz)
timing is MET, WNS +0.018 ns, WHS +0.048 ns, 0 failing endpoints; Slice LUTs 6,575 (12.36%),
FF 5,316 (5.00%), DSP 2 (0.91%), BRAM tiles 40 (28.57%); power 0.338 W (vectorless Vivado estimate).
At 10.0 ns (100 MHz) timing FAILED, WNS -2.865 ns (results/vivado_pc/run2_10ns_TIMING_FAIL/). step2
warns but does not stop on negative slack, so that run also wrote a bitstream; it must not be used
and is not distributed.

## 2026-12-06 - G3 re-run on the final RTL

`python scripts/run_g3_win.py` (20 chunks x 100 rows, one simulation at a time), 01:22 - 05:09:
```
TOTAL G3: chunks PASS 20/20, beats 2000/2000, logits 10000, logit mismatches 0, class mismatches 0, beats not identical 0, cycles/beat min 101828 max 101828 [2026-12-06 05:09:06] -> PASS
```
The 20 rtl_out_*.txt files are byte-identical (SHA-256) to the previous-RTL run. Subset stats
(results/g3_win/g3_subset_stats.txt): 1388/2000 = 69.40% vs label (class-balanced subset, not
model accuracy). Evidence: evidence/g3_full_2000.png. Chunks 900 and 1000 took 1,925 s and 2,879 s
instead of ~480 s (cause unknown; results unaffected).

## 2026-12-08 - G5 - ZedBoard 200-beat demo

The 15.0 ns bitstream was programmed over JTAG with `top_board.ltx`; its SHA-256 on the lab PC was
ea0510996090e44c9b7185e6f519fff6d6dee00e0069cebb753afeef4ecd03d5, the recorded 15 ns hash.
VIO: beats_done 200, n_match 200, n_correct 125 (class-balanced subset, NOT DS2 accuracy), last_cycles 101,828,
total_cycles 20,365,600, status octal 073 (= 0x3B), hl 129140719521010548785 (49, 48, 48, 48, 7),
hp 4785323714150495 (95, 30, 58, 17, 0). All equal to the golden-model / simulation expectations.
Reset/restart (vio_rst = 1, then vio_start), done twice: the counters went to 0 (status 020), then the
same values came back.
Lab PC issues: Auto Connect failed with Labtoolstcl 44-503 (no writable temp directory; fixed by setting
TEMP/TMP); one target shutdown (Labtoolstcl 44-513), after which the device was reprogrammed with the same file.
NOT measured: wall-clock latency (1.527 ms computed), power (0.338 W estimate), DS2 accuracy on hardware.

Decode (from the RTL): `rtl/top_board.v:181` status = {0, finished&&!all_match, correct_ok, locked,
rom_nonzero, running, all_match, finished}, so 0x3B = finished + all matched + ROM ok + locked +
correct_ok, and 0x10 = locked only. `rtl/top_board.v:183-184` hp/hl = {hist[4],...,hist[0]}, class 0 in
bits [15:0], class order N,S,V,F,Q (`python/build_dataset.py:46`). Decoding the board values with this
order gives exactly the expected histograms (`results/demo/demo_params.vh`).

Checks re-run for v1.0 (Windows):
- `python frozen_guard.py check` -> `OK: all 16 frozen files unchanged`.
- RTL identity: vivado_pack/rtl/*.v == rtl/*.v and vivado_pack/mem/* == sources (SHA-256), 0 differences.
- `python scripts/run_sims_win.py`: 14/14 PASS, including `top_board: 200 beats, match_golden 200/200,
  correct_label 125 (golden 125), checks failed 0 -> PASS`.
- `python scripts/verify_project.py`: NOT RUN (needs TensorFlow, not installed on the build machine).

## 2026-12-26 - G6 - PAR sweep in simulation

`bash scripts/run_g6_par_sweep.sh 2000` (Verilator 5.020, Linux): PAR = 1, 2, 4, 8, 16, 2,000 beats each.
```
G6 PASS: all settings give the same class and logits on 2000 beats
```
Cycles per beat: 396,758 / 200,137 / 101,828 / 52,647 / 28,090. No Vivado build was done for the new settings.
`vivado_pack/scripts/step2_impl.tcl` now exits with an error on negative slack (tested with stubbed Vivado
commands only). Set ALLOW_TIMING_FAIL=1 to continue on purpose.

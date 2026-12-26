# Results

Version 1.0 (2026-12-08). Every number names its source file (paths are relative to the repository root).
**Vivado: full build done on the Vivado PC (Vivado v2023.2): timing met at 66.67 MHz, failed at
100 MHz, margin 18 ps; bitstream written. Board: 200-beat demo VERIFIED on the ZedBoard
(2026-12-08): 200/200 hardware classes equal the golden model (read over JTAG/VIO).** DS2 accuracy
was NOT measured on hardware; latency is computed and power is a Vivado estimate.
Sections 1-3 are RTL **simulation** results (Icarus Verilog 12); section 4 is Vivado; section 5
is the board; section 6 lists the known limitations.

## 1. Model accuracy, DS2 inter-patient test set (49,698 beats)

| Version | Status | Overall | N Se/PPV | S Se/PPV | V Se/PPV | F Se/PPV | Source |
|---|---|---|---|---|---|---|---|
| FP32 (frozen) | VERIFIED (saved file) | 89.08% | 90.92 / 98.10 | 50.84 / 45.81 | 93.26 / 66.94 | 27.06 / 4.94 | results/fp32_reference.txt |
| INT8 weights + inputs, float activations | VERIFIED (saved file) | 89.09% | 90.86 / 98.14 | 52.48 / 46.91 | 93.32 / 66.63 | 27.58 / 5.00 | results/int8_validation.txt |
| Integer golden model (= the hardware arithmetic) | VERIFIED (Linux log) | 90.18% | 91.87 / 98.26 | 59.44 / 45.96 | 92.98 / 69.39 | 21.91 / 5.24 | results/linux_logs/golden/g1_eval.txt |

Q (7 beats): 0% for every version. The golden model agrees with float-activation INT8 on
97.62% of beats. The difference is a floor-rounding effect on borderline beats (36.5% of the
differing beats are from record 214), not a better model. On DS1 the gap is under 0.1 pp
(results/linux_logs/golden/g1_cause_analysis.txt). G1 failed its original rule (+/-0.30 pp,
>= 99% agreement). After seeing the DS2 result, G1 was amended (text in
[HARDWARE_SPEC.md](HARDWARE_SPEC.md) section 3 and [BUILD_LOG.md](BUILD_LOG.md)): the golden model must implement the spec
bit-exactly, and DS2 numbers are reported as measured.

DS1-only input/RR calibration gives the same shifts as the frozen ones
(results/ds1_scale_check.txt).

## 2. RTL = golden model (simulation, Windows, 2026-12-05)

| Test | Vectors | Result | Log |
|---|---|---|---|
| mac_pe | 100 random | PASS | results/win/tb_mac_pe.log |
| mac_array_2x2 | 100 random | PASS | results/win/tb_mac_array_2x2.log |
| conv_layer1 (original RTL) vs Python | 8 real DS2 beats | PASS, 0 mismatches | results/win/layer1_golden_rtl.log |
| golden layer 1 vs verified layer-1 reference | 7 vector sets + 300 beats | 0 mismatches / 864,512 | results/win/golden_check_l1.log |
| conv1 (generic engine) | 200 beats + 7 corners | 0 / 291,456 | results/win/tb_conv1g.log |
| conv2 + pool | 200 + 7 | 0 / 278,208 | results/win/tb_conv2.log |
| conv3 + pool | 200 + 7 | 0 / 132,480 | results/win/tb_conv3.log |
| dense 640->32 | 200 + 7 | 0 / 6,624 | results/win/tb_dense.log |
| RR dense 4->16 | 200 + 7 | 0 / 3,312 | results/win/tb_dense_rr.log |
| concat (48) | 200 + 7 | 0 / 9,936 | results/win/tb_concat.log |
| dense_2 + argmax | 200 + 7 + 3 ties, 12 directed | 0 / 1,050 logits, 0 class | results/win/tb_dense2_argmax.log |
| whole network (G3-lite) | subset rows 0-19 | 0 / 100 logits, 0 class | results/win/g3lite_network_20.log |
| board top level (ROM -> network -> counters) | subset rows 0-199 | 200/200 class == golden; 125 correct vs label (golden: 125) | results/win/tb_top_board.log |
| **G3 whole network** (final RTL, per-lane weight ROMs, 2026-12-06) | subset rows 0-1999 (20 chunks x 100) | **0 / 10,000 logits, 0 class, 2000/2000 beats identical**, 101,828 cycles every beat | results/g3_win/g3_chunks.log |
| G3 whole network (previous RTL, before the weight-ROM fix, 2026-12-05) | same rows | 0 / 10,000 logits; its 20 rtl_out files are byte-identical to the current-RTL run | results/g3_win_prev_rtl/g3_chunks.log |

G3 subset accuracy (RTL predictions vs true labels, current RTL, results/g3_win/g3_subset_stats.txt; same as the previous RTL):
1388/2000 = 69.40% correct. Sensitivity: N 91.6% (490/535), S 59.8% (320/535),
V 92.1% (493/535), F 21.9% (85/388), Q 0.0% (0/7). This is a **class-balanced subset,
not model accuracy**; it is a consistency check only.

Note on "125/200 correct": this is the accuracy on a **class-balanced subset** (about 49 N,
48 S, 48 V, 48 F, 7 Q, drawn with seed 42), **not model accuracy**. The model accuracy on
DS2 is the golden model's 90.18% (section 1). The subset over-represents the hard S and F
classes, so its accuracy is much lower.

Honest sentence: "The RTL produces bit-identical outputs to an integer model that scores
90.18% on DS2. Bit-identity of all 5 logits was verified on 2,000 stratified DS2 beats in
whole-network simulation (0 mismatches in 10,000 logits)." This applies to the final RTL
(per-lane weight ROMs), the RTL that was built in Vivado: the full 2,000-beat G3 was
re-run on it on 2026-12-06 with 0 logit mismatches.

## 3. Speed (simulation cycle counts, PAR = 4)

| Block | Cycles | Source |
|---|---|---|
| conv1+pool | 7,041 | tb_conv1g.log |
| conv2+pool | 57,121 | tb_conv2.log |
| conv3+pool | 32,321 | tb_conv3.log |
| dense 640->32 | 5,177 | tb_dense.log |
| RR dense | 45 | tb_dense_rr.log |
| dense_2 + argmax | 111 | tb_dense2_argmax.log |
| **whole network, per beat** | **101,828** (same for every beat) | g3lite_network_20.log, tb_top_board.log |
| board demo, 200 beats incl. loading | 20,403,400 | tb_top_board.log |

Latency at the timing-met clock of 66.67 MHz (15.0 ns): 101,828 x 15 ns = **1.527 ms per beat**
(calculated from the cycle count and the Vivado clock; not measured). On the board the VIO read
last_cycles = 101,828 and total_cycles = 20,365,600 (= 200 x 101,828), so the **cycle count** is
confirmed on hardware; the wall-clock time was not measured.
100 MHz (which would give 1.02 ms) failed timing, so it is not claimed.

### PAR sweep (G6, simulation only)

| PAR | Cycles per beat | Speed-up over PAR = 1 | Logit mismatches (2,000 beats) |
|---:|---:|---:|---:|
| 1 | 396,758 | 1.00x | 0 / 10,000 |
| 2 | 200,137 | 1.98x | 0 / 10,000 |
| 4 | 101,828 | 3.90x | 0 / 10,000 |
| 8 | 52,647 | 7.54x | 0 / 10,000 |
| 16 | 28,090 | 14.12x | 0 / 10,000 |

Source: results/g6/ (scripts/run_g6_par_sweep.sh, Verilator 5.020). Verilator and Icarus gave byte-identical
output files for PAR = 4 on rows 0-19. Only PAR = 4 was built in Vivado, so time per beat, LUT, DSP and BRAM
are UNKNOWN for the other settings.

## 4. FPGA resources, timing, power
**Synthesis (Vivado v2023.2, fixed RTL): PASSED**, 0 errors, 0 critical
warnings. Post-synthesis cells: DSP48 2, RAMB 44 (8 RAMB18E1 + 36 RAMB36E1), LUT 7,243, FF 4,575
(results/vivado_pc/run2_step1_synth_FIXED_RTL.log). These are synthesis numbers, not post-route
utilization. The 2 DSP48 are address multipliers (constant 0x280); the INT8 MACs are in
LUT/CARRY4 fabric, so this is not a DSP-based MAC array.
Earlier failed attempt (previous RTL): DSP48 0, RAMB 16: a broken netlist, NOT a resource result.

**Implementation + timing + bitstream (Vivado v2023.2, Vivado PC, CLOCK_PERIOD 15.0 ns).**
Every number below is **from the report files** in results/vivado_pc/run3_15ns_MET/reports/
(and run2_10ns_TIMING_FAIL/reports/ for 100 MHz).

| Clock | Result | WNS | WHS | Failing endpoints | Source |
|---|---|---|---|---|---|
| 66.67 MHz (15.0 ns) | **timing MET** ("All user specified timing constraints are met") | +0.018 ns (18 ps margin) | +0.048 ns | 0 of 12,068 setup, 0 of 12,052 hold | impl_timing_summary.rpt |
| 100 MHz (10.0 ns) | **timing FAILED** | -2.865 ns | +0.045 ns | - | run2_10ns_TIMING_FAIL/reports/impl_summary.txt |

Worst setup path at 66.67 MHz (impl_timing_summary.rpt): `net/lg_reg[0][10]` -> `hist_pred_reg[3][14]`,
data path 14.567 ns (logic 5.727 ns, route 8.840 ns), 24 logic levels (15 CARRY4). This is the
argmax + demo histogram logic in top_board (logit register -> class -> histogram counter), not
the MAC datapath.

Post-route utilization at 66.67 MHz (impl_utilization.rpt):

| Resource | Used | Available | % |
|---|---|---|---|
| Slice LUTs | 6,575 (6,545 logic + 30 memory) | 53,200 | 12.36% |
| Slice Registers (FF) | 5,316 | 106,400 | 5.00% |
| DSP48E1 | 2 | 220 | 0.91% |
| Block RAM tiles | 40 (36 RAMB36 + 8 RAMB18) | 140 | 28.57% |

Note: impl_summary.txt prints "LUT cells: 7779". That is the number of LUT primitive cells
(LUT1..LUT6 rows of the primitives table sum to 7,779); several small LUT functions can share
one physical 6-input LUT, so it is **not** the utilization figure. Use Slice LUTs 6,575.

Power (impl_power.rpt): **Vivado estimate, not measured.** Total on-chip 0.338 W = dynamic
0.227 W + device static 0.112 W; confidence level Medium. Vectorless: no simulation activity file
was given ("User specified less than 25% of internal nodes"). The total includes the debug logic:
dbg_hub (0.002 W) and the VIO (inside top_board).

Bitstream: top_board.bit (SHA-256 EA0510996090E44C9B7185E6F519FFF6D6DEE00E0069CEBB753AFEEF4ECD03D5)
+ top_board.ltx. Since v1.0 they are not tracked in git; they are attached to the GitHub Release v1.0
(hashes in results/board/bitstream_sha256.txt). step3 log: `write_bitstream completed successfully`; DRC 0 errors, 30 warnings
(20 x REQP-1839: the demo-ROM address register is driven by the reset shifter `rst_sh`, which has an
asynchronous reset from MMCM lock; the ROM is read-only so no contents can be corrupted; low risk;
the board run and two reset/restart cycles gave correct results, which is consistent with this but
does not prove it in general).
Caution: the 100 MHz run ALSO wrote a bitstream (step2 warns but does not stop on WNS < 0). That
bitstream failed timing and must not be used; it is not in this repository.
The margin is only 18 ps, so 66.67 MHz is close to this design's limit with these settings.
Known before Vivado: 26,496 INT8 weights (25.88 KB) + demo ROM 36,800 bytes. Both are small
compared with the 140 BRAM36 (about 560 KB) of the XC7Z020 (simple arithmetic, not a Vivado number).

Limitation: Post-synthesis / post-route functional simulation was not run; the board test (section 5)
was the first hardware check of the synthesized design.

## 5. Board (ZedBoard XC7Z020, 2026-12-08): 200-beat demo
**VERIFIED on the board** (VIO readout, screenshots and details in results/board/README.md). Programmed
over JTAG with the 15.0 ns bitstream; SHA-256 of the programmed file, computed on the lab PC:
ea0510996090e44c9b7185e6f519fff6d6dee00e0069cebb753afeef4ecd03d5 (equals the recorded 15 ns hash).

| VIO probe | Board | Expected (golden / simulation) |
|---|---|---|
| beats_done | 200 | 200 |
| n_match (hardware class == golden class) | **200** | 200 |
| n_correct (class == label, class-balanced subset, **NOT DS2 accuracy**) | 125 | 125 |
| last_cycles | 101,828 | 101,828 |
| total_cycles | 20,365,600 | 20,365,600 |
| status[7:0] | octal 073 = 0x3B finished; octal 020 = 0x10 after reset | 0x3B |
| hl (true labels N,S,V,F,Q) | 49, 48, 48, 48, 7 | 49, 48, 48, 48, 7 |
| hp (predicted N,S,V,F,Q) | 95, 30, 58, 17, 0 | 95, 30, 58, 17, 0 |

status 0x3B = finished, all 200 matched, ROM non-zero, MMCM locked, n_correct == 125, no error, not
running; 0x10 = only "MMCM locked" (rtl/top_board.v line 181). hl/hp field order N [15:0] ... Q [79:64]
(rtl/top_board.v lines 183-184; class index order from python/build_dataset.py line 46).
Repeat run, done twice: vio_rst = 1 cleared all counters (status 020); releasing reset and setting
vio_start gave the same values, with identical hl and hp.
Lab notes: Auto Connect first failed with Labtoolstcl 44-503 (no writable temp directory; fixed by
setting TEMP/TMP); one target shutdown (Labtoolstcl 44-513), and the device was reprogrammed with the same file.

**NOT measured on the board:** wall-clock time per beat (1.527 ms is computed), power (0.338 W is a
Vivado estimate), DS2 accuracy on hardware (only 200 stored beats ran).

## 6. Known limitations
- Vivado step 2 now stops on negative slack. The v1.0 script did not, so a 100 MHz bitstream that failed timing
  exists on the Vivado PC; never use or release it. The new stop was tested with stubbed commands, not in Vivado.
- Post-synthesis / post-route functional simulation: NOT RUN.
- G6 PAR sweep: PASS in simulation on 2,000 beats; Vivado results exist only for PAR = 4.
- "Independent for-loop model, 0 mismatches" (part of G1): no log in this repository, UNKNOWN.
- Latency 1.527 ms/beat is computed (cycles x clock period), not timed; power 0.338 W is a vectorless Vivado estimate.
- DS2 accuracy was not measured on hardware. The board ran a 200-beat class-balanced demo; 90.18% is the
  integer golden model on DS2, which the RTL matches bit-exactly in simulation (2,000 beats, 10,000 logits).
- Timing margin at 66.67 MHz is only 18 ps; 100 MHz failed (WNS -2.865 ns).
- The INT8 MACs are in LUT/CARRY4 fabric; the 2 DSP48 are address multipliers (not a DSP MAC array).

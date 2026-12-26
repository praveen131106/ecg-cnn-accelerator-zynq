# vivado_pack: build the ZedBoard bitstream on the Vivado PC

This folder is self-contained. Copy the **whole `vivado_pack` folder** to the PC that has Vivado.
All paths inside are relative to this folder, so it can go anywhere. Avoid very long paths.

Status of this pack (2026-12-06, second version; board line updated 2026-12-08): simulated with
Icarus Verilog on Windows, built in Vivado (below). **Board: the 200-beat demo ran on the ZedBoard on
2026-12-08 with this build (200/200 matches with golden; see results/board/README.md in the main repo).**
History: the first pack version was run in Vivado 2023.2 on the Vivado PC (step 1 only). Its
sanity check stopped it correctly (DSP48=0, RAMB=16): Vivado ignored the `initial`-block loop
that filled the weight ROM (`Synth 8-311`, `Net wrom ... does not have driver`). This version
reads the weights with `$readmemh` + a registered read in every lane instead. This version was
then built in Vivado 2023.2 on the Vivado PC (synthesis, implementation, bitstream; timing met at
15.0 ns; see section 2). The RTL in this pack passed the full 2,000-beat whole-network simulation
(0 logit mismatches) in the main repo.

## What it builds

`rtl/top_board.v`: on-chip ROM with 200 fixed test beats -> the verified INT8 network -> class.
It compares each class with the true label and with the golden model's class, and counts the
results. The counters can be read over JTAG with a VIO core, and 8 LEDs show the summary.
In simulation (`sim/run_sim.*`, or `tb/tb_top_board.v` in the main repo) it gives:
200 beats, 200/200 match golden, 125 correct vs label.

## 1. Run it (one command)

Windows (`cmd.exe`, not PowerShell):
```bat
call <Vivado install folder>\2023.2\settings64.bat
cd /d <where you copied it>\vivado_pack
run_all.bat
```
Linux:
```bash
source /tools/Xilinx/Vivado/<version>/settings64.sh
cd vivado_pack && bash run_all.sh
```
(Replace `<Vivado install folder>` with the folder where Vivado is installed.)
**Before copying: delete the old `vivado_pack` folder on the Vivado PC** (including its old
`build/`, `logs/`, `reports/`), so no file from the first version is left behind.
The steps run one after another: `step1_synth` -> `step2_impl` -> `step3_bit`. It stops at
the first step that fails. Run it through `run_all`: step 1 checks its own log file, which
`run_all` names.
To run one step on its own: `vivado -mode batch -source scripts/step2_impl.tcl`
(each step reads the checkpoint the step before it wrote).

Expected time: not recorded for the run on the Vivado PC (see the timestamps in `logs/`). For a
design this small, a guess is 5-30 minutes in total on a laptop. Run nothing else heavy at the same time.

## 2. What to check after each step

**Step 1 (synthesis)** prints `STEP 1 DONE` and writes `reports/synth_summary.txt`.
It **stops by itself** in any of these cases:
- `PREFLIGHT FAILED` (before synthesis): an `initial` block in `rtl/` does more than `$readmemh`
  or set a constant. Vivado would ignore it (this is what broke the first version).
- `LOG CHECK FAILED`: the synthesis log has a line STARTING with `WARNING: [Synth 8-311]`, or a
  line starting with `WARNING: [Synth 8-3848]` (no driver) that points into `rtl/`. Echoed Tcl
  source and Vivado IP internals (e.g. `vio_0` `sl_iport0`) are not counted.
  (`run_all` checks the log again after step 1 with the same rule.)
- `SANITY CHECK FAILED`: DSP48 = 0 or RAMB < 30 after synthesis (the fixed design gave 44 RAMB
  on the Vivado PC; the broken one gave 16).
Seen on the Vivado PC with this RTL (2026-12-06): synthesis completed, DSP48=2 RAMB=44 LUT=7243
FF=4575. The first log check then failed on two false positives; that check is fixed in this version.
Full build at 15.0 ns (from the report files): timing MET (WNS +0.018 ns, WHS +0.048 ns, 0 failing
endpoints), bitstream written. Utilization: Slice LUTs 6,575 (12.36%), FF 5,316 (5.00%), DSP 2
(0.91%), Block RAM tiles 40 (28.57%). ("LUT cells: 7779" in impl_summary.txt counts LUT primitive
cells, not utilization.) Power 0.338 W in `reports/impl_power.rpt` is a **Vivado estimate**
(vectorless, confidence Medium), not a measurement.
Step 2 stops with an error when WNS or WHS is below 0 (set ALLOW_TIMING_FAIL=1 to continue on purpose).
Always check `reports/impl_summary.txt` says "timing MET" before using a .bit file.
Harmless console lines: `ECHO is off.` (printed by Vivado's own launcher batch file) and
`The system cannot find the path specified.` (printed by a Windows command Vivado runs
internally; synthesis still completes with 0 errors).
- In `logs/vivado_step1_synth.log`, search for `readmem`, `CRITICAL WARNING` and `latch`.
  There must be no message saying a memory file could not be opened, and no latch.

**Step 2 (implementation)** writes `reports/impl_summary.txt` and the reports.
- **WNS >= 0 and WHS >= 0** (line "timing MET"). The default is now `set CLOCK_PERIOD 15.0`
  (66.67 MHz). From the report files of the Vivado PC run (2026-12-06): timing **MET at 66.67 MHz** (WNS
  +0.018 ns, i.e. only 18 ps of margin; WHS +0.048 ns), **FAILED at 100 MHz** (10.0 ns, WNS
  -2.865 ns). If WNS < 0 on another PC or Vivado version, use `20.0` (50 MHz) and run
  `run_all` again. Only the internal core clock changes; the board oscillator stays at 100 MHz.
- `reports/impl_utilization.rpt`: copy the Slice LUTs, Slice Registers, DSPs and Block RAM
  Tile numbers (with %) into docs/RESULTS.md. Limits: 53,200 LUT, 106,400 FF, 220 DSP, 140 BRAM36.
- `reports/impl_power.rpt`: total on-chip power. Write it as a **"Vivado estimate"**. It is
  not a measurement.
- `reports/impl_drc.rpt`: no errors.

**Step 3 (bitstream)** writes `build/top_board.bit` and `build/top_board.ltx`.

## 3. What to copy back to the main project

- `build/top_board.bit`, `build/top_board.ltx`
- the whole `reports/` folder
- the whole `logs/` folder (`vivado_step1_synth.log`, `vivado_step2_impl.log`, `vivado_step3_bit.log`)
- if `CLOCK_PERIOD` was changed: `scripts/step1_synth.tcl`

Screenshots to take in the Vivado GUI (open `build/post_route.dcp` with File > Checkpoint > Open):
timing summary (Report Timing Summary), utilization (Report Utilization), power
(Report Power), and the top-level schematic (Schematic). Name them evidence/vivado_*.png.

## 4. Folder contents

| Path | What |
|---|---|
| `rtl/` | the RTL, copied from the verified repo by `scripts/make_vivado_pack.py` |
| `rtl_templates/` | `net_params.vh`, `demo_params.vh` with `mem/...` paths. step1 writes absolute-path copies to `build/gen/` |
| `mem/` | every memory file: 6 weight files, 6 bias files, `demo_beats.mem`, `demo_meta.mem` |
| `constraints/zedboard_top.xdc` | clock Y9 (100 MHz), LEDs LD0..LD7 |
| `scripts/step*.tcl` | the three Vivado steps |
| `sim/` | optional Icarus re-check of this pack (`sim\run_sim.bat`): must print `-> PASS` |
| `MANIFEST.txt` | SHA-256 of the generated files |

Pin note: Y9 and T22 (LD0) are copied from the bring-up design that already worked. LD1..LD7
(T21, U22, U21, V22, W22, U19, U14) come from the Digilent ZedBoard master XDC. If one LED
never lights, check its pin first.

# ZedBoard test checklist (manual steps)

**Done on 2026-12-08** on the ZedBoard (results in `results/board/README.md`).
Each step below is marked `[x]` done (with the observed value), `[ ]` not done, or "not recorded".
The expectations were not changed. Every observed value equals the expected value.

**Result: 200-beat demo VERIFIED on the board.** beats_done 200, n_match 200, n_correct 125,
last_cycles 101,828, total_cycles 20,365,600, status 0x3B (octal 073). DS2 accuracy, wall-clock
time and power were NOT measured.

## 0. Before you start
- [x] `vivado_pack/run_all.bat` finished on the Vivado PC: `build/top_board.bit` and `build/top_board.ltx` exist.
      Programmed file: `E:/vivado_pack/build/top_board.bit`. Its SHA-256 on the lab PC was
      ea0510996090e44c9b7185e6f519fff6d6dee00e0069cebb753afeef4ecd03d5 = the recorded 15.0 ns hash
      (`results/board/screenshots/tcl_bitstream_path_and_hash.jpg`). Since v1.0 the .bit/.ltx are not in
      git; they are attached to the GitHub Release v1.0. Use ONLY this 15.0 ns bitstream; the 10.0 ns run
      also wrote one, but it failed timing.
- [x] `reports/impl_summary.txt` says **timing MET** (WNS +0.018 ns, results/vivado_pc/run3_15ns_MET/).
- [x] `CLOCK_PERIOD` used: **15.0 ns = 66.67 MHz** (timing MET, WNS +0.018 ns, WHS +0.048 ns; 100 MHz FAILED, WNS -2.865 ns).

## 1. Connect and power
- [ ] Boot-mode jumpers JP7-JP11 in JTAG mode: not recorded (programming over JTAG worked).
- [x] Power on: the green power LED is on in `results/board/photos/zedboard_leds_after_run.jpg`.
- [x] Micro-USB into **J17 (PROG / JTAG)**: Hardware Manager connected to `xilinx_tcf/Digilent/210248773644`.
      Note: on the lab PC, Auto Connect first failed with `Labtoolstcl 44-503` (no writable temp directory).
      Setting `TEMP` and `TMP` to a writable folder fixed it.

## 2. Program over JTAG
1. Open Vivado -> **Open Hardware Manager** -> **Open Target -> Auto Connect**.
   You should see `xc7z020_1` (and `arm_dap`).
2. Right-click `xc7z020_1` -> **Program Device**.
   - Bitstream file: `build/top_board.bit`
   - Debug probes file: `build/top_board.ltx`
3. Click **Program**. LD12 (DONE, blue) lights up when configuration is finished.

- [x] Programmed with `top_board.bit` + `top_board.ltx`; the blue DONE LED is on in the photo. The target shut
      down once (`Labtoolstcl 44-513`); the device was reprogrammed with the same file.

## 3. Read the LEDs (the run starts by itself, about 0.31 s at 66.67 MHz)

| LED | Meaning | Expected | Observed (photo `results/board/photos/zedboard_leds_after_run.jpg`) |
|---|---|---|---|
| LD0 | run finished | ON | ON |
| LD1 | all 200 beats matched the golden model | **ON** (the main claim) | ON |
| LD2 | running | OFF (only on for a moment) | OFF |
| LD3 | demo ROM is not all zeros | ON | ON |
| LD4 | MMCM clock locked | ON | ON |
| LD5 | label-correct count = 125 (the golden model's count) | ON | ON |
| LD6 | heartbeat | blinking (about 0.5 Hz at 66.67 MHz: 2^27 cycles per period) | OFF in the still photo; blinking not recorded |
| LD7 | ERROR: finished but not all matched golden | **OFF** | OFF |

## 4. Read the counters with the VIO
In Hardware Manager the `hw_vio_1` window opens (if not: Window -> Dashboard -> add the VIO).
Click **+** and add all probes. Set the radix to **Unsigned decimal**.

| Probe | Name in RTL | Expected (from the simulation and the golden model) | Observed 2026-12-08 |
|---|---|---|---|
| probe_in0 | beats_done | **200** | 200 |
| probe_in1 | n_match (hardware class == golden class) | **200** | **200** |
| probe_in2 | n_correct (hardware class == true label) | **125** (62.5% on this class-balanced subset; NOT the DS2 accuracy) | 125 |
| probe_in3 | total_cycles (network compute cycles, all beats) | **20,365,600** (= 200 x 101,828) | 20,365,600 |
| probe_in4 | predicted-class histogram, 5 x 16 bits, N in the lowest 16 bits | N 95, S 30, V 58, F 17, Q 0 (hex `0000_0011_003A_001E_005F`) | 4785323714150495 (decimal) = 95, 30, 58, 17, 0 |
| probe_in5 | true-label histogram | N 49, S 48, V 48, F 48, Q 7 (hex `0007_0030_0030_0030_0031`) | 129140719521010548785 (decimal) = 49, 48, 48, 48, 7 |
| probe_in6 | status bits (same order as LEDs, bit 0 = LD0) | bits 0,1,3,4,5 = 1, bit 6 = 0 (bit 6 is the error flag; no heartbeat here) -> `0x3B` | octal 073 = 0x3B (octal 020 = 0x10 while in reset) |
| probe_in7 | cycles of the last beat | **101,828** | 101,828 |
| probe_out0 | reset (write 1, then 0) | starts at 0 | 0; set to 1 -> all counters 0 |
| probe_out1 | start (write 0 -> 1) | runs the 200 beats again; the values above must come back | same values came back |

The VIO showed status in octal (`[O] 073`) and the other probes in unsigned decimal (`[U]`).
Field order of probe_in4/5 from rtl/top_board.v lines 183-184: N [15:0], S [31:16], V [47:32], F [63:48], Q [79:64].

- [x] Repeat test, done twice: vio_rst = 1 cleared everything (status 020); after releasing reset and setting
      vio_start the same values came back, with identical hl and hp
      (`results/board/screenshots/vio_02` .. `vio_05`).

## 5. Photos and screenshots (saved in `results/board/` and `results/vivado/`, not `evidence/board_*`)
- [x] Photo of the board with LD0, LD1, LD3, LD4, LD5 on and LD7 off: `results/board/photos/zedboard_leds_after_run.jpg`
- [ ] Dedicated screenshot of Hardware Manager after programming with the .ltx loaded: not taken. The setup photo
      `results/board/photos/setup_zedboard_laptop.jpg` shows the hardware tree and the VIO window.
- [x] VIO window with all probes: `results/board/screenshots/vio_01_first_readout.png`
- [x] VIO after reset and after a second run: `results/board/screenshots/vio_02` .. `vio_05`
- [x] Vivado screenshots: `results/vivado/` (timing summary, utilization, power labelled "estimate", schematic)
- [x] Real numbers written into RESULTS.md section 5 ("VERIFIED on the board, 2026-12-08")

## 6. If something is wrong
| Symptom | Likely cause |
|---|---|
| No device in Hardware Manager | cable in J14 instead of J17, board not powered, or a driver problem (reinstall the Digilent cable drivers) |
| LD12 (DONE) never lights | wrong bitstream or boot jumpers not in JTAG mode |
| LD4 off | MMCM not locked: clock pin or CLOCK_PERIOD problem |
| LD3 off, counters 0 | the ROM is empty: a .mem file was not read during synthesis (check the step1 log for "readmem") |
| LD0 never on | stuck network: check the bitstream is the 15.0 ns (timing MET) one; else try CLOCK_PERIOD 20.0 |
| n_match < 200 (LD7 on) | real hardware/simulation difference. Write down the value. Usually a timing problem (WNS < 0); rebuild slower and test again |
| One LED never lights | check its pin in constraints/zedboard_top.xdc against the ZedBoard master XDC |
| VIO window empty / "no debug cores" | the .ltx was not loaded, or JTAG clock too fast: set the JTAG frequency lower in Open Target |

What you can claim after a successful test: "On the ZedBoard, the accelerator classified 200
stored DS2 test beats, and its class matched the integer golden model on 200/200 beats
(read over JTAG/VIO)." Nothing about power was measured unless you used a meter.
This claim now holds (2026-12-08). No power meter was used, so power remains a Vivado estimate.

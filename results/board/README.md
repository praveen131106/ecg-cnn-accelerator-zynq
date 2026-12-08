# Board result: ZedBoard (XC7Z020), 8 December 2026

**What ran:** a **200-beat demo**. The design stores the first 200 rows of the fixed 2,000-beat DS2
subset (`results/subset_indices.txt`, seed 42) in on-chip ROM. It classifies them with the
verified RTL network and counts the results. The counters are read over JTAG with a Vivado VIO.
This is **not** a DS2 accuracy measurement and **not** a deployment.

| Item | Value |
|---|---|
| Bitstream | 15.0 ns build (66.67 MHz, timing met), `top_board.bit` + `top_board.ltx` |
| Bitstream SHA-256 (computed on the lab PC, on the programmed file `E:/vivado_pack/build/top_board.bit`) | `ea0510996090e44c9b7185e6f519fff6d6dee00e0069cebb753afeef4ecd03d5`: equals the recorded 15 ns hash ([bitstream_sha256.txt](bitstream_sha256.txt)) |
| Tool | Vivado 2023.2 Hardware Manager, JTAG (Digilent cable 210248773644) |

## VIO readout (VERIFIED on the board, screenshots below)

| Probe | Read on the board | Expected (golden model / simulation) | Meaning |
|---|---|---|---|
| beats_done | 200 | 200 | beats classified |
| n_match | **200** | 200 | hardware class == integer golden-model class (the core claim) |
| n_correct | 125 | 125 | hardware class == cardiologist label on this **class-balanced subset** (62.5%). **NOT DS2 accuracy** |
| last_cycles | 101,828 | 101,828 | network clock cycles of the last beat |
| total_cycles | 20,365,600 | 20,365,600 (= 200 x 101,828) | network cycles summed over all beats |
| status[7:0] | octal 073 (= 0x3B) when finished; octal 020 (= 0x10) after reset | 0x3B | see the decode below |
| hl[79:0] (true-label histogram) | 129140719521010548785 -> N 49, S 48, V 48, F 48, Q 7 | 49, 48, 48, 48, 7 | |
| hp[79:0] (predicted-class histogram) | 4785323714150495 -> N 95, S 30, V 58, F 17, Q 0 | 95, 30, 58, 17, 0 | |

Expected values: `results/demo/demo_info.txt`, `results/demo/demo_params.vh`. The same values come from
the board-top simulation `results/win/tb_top_board.log` (200/200, 125).

**Repeat run (VERIFIED, done twice).** Setting `vio_rst = 1` cleared every counter to 0 (status 020).
Then `vio_rst` was released and `vio_start` set, and the same values came back, with identical `hl` and `hp`.

### Decoding status, hl, hp (from the RTL, `rtl/top_board.v`)
- `status` (line 181) = `{1'b0, finished && !all_match, correct_ok, locked, rom_nonzero, running, all_match, finished}`,
  bit 7 down to bit 0. These are the LED meanings without the heartbeat:

  | bit | 7 | 6 | 5 | 4 | 3 | 2 | 1 | 0 |
  |---|---|---|---|---|---|---|---|---|
  | signal | 0 (constant) | error: finished, not all matched | n_correct == 125 | MMCM locked | ROM not all zeros | running | all 200 matched | finished |
  | 0x3B (finished) | 0 | 0 | 1 | 1 | 1 | 0 | 1 | 1 |
  | 0x10 (after reset) | 0 | 0 | 0 | 1 | 0 | 0 | 0 | 0 |

- `hp` (line 183) = `{hist_pred[4], hist_pred[3], hist_pred[2], hist_pred[1], hist_pred[0]}` and
  `hl` (line 184) = the same for `hist_label`. These are five 16-bit fields, with class 0 in bits [15:0].
  The class index order is `CLASSES = ['N', 'S', 'V', 'F', 'Q']` (`python/build_dataset.py` line 46), so the
  field order is **N [15:0], S [31:16], V [47:32], F [63:48], Q [79:64]**. The assumption in the
  board notes is therefore confirmed from the RTL. Each field sums to 200.

## NOT measured on the board
- **Wall-clock time per beat.** 1.527 ms is **computed**: 101,828 cycles x 15 ns. No timer was read on the board.
- **Power.** 0.338 W is a **Vivado vectorless estimate** (`results/vivado_pc/run3_15ns_MET/reports/impl_power.rpt`). No meter was used.
- **DS2 accuracy on hardware.** Only 200 stored beats ran. The DS2 figure (90.18%) is from the
  integer golden model, which the RTL matches bit-exactly in simulation.

## Session notes
- The lab PC first failed **Auto Connect** with `Labtoolstcl 44-503`: there was no writable temp directory.
  Setting `TEMP` and `TMP` to a writable folder fixed it.
- Once, the target shut down (`Labtoolstcl 44-513`). The device was reprogrammed with the same file.
- In the Tcl-console photo, three `get_property` commands give errors (`Common 17-53`, `17-163`).
  They are property queries without an object argument and do not affect the result. The `certutil -hashfile` line below them gives the hash.

## Images
| File | What it shows |
|---|---|
| [screenshots/vio_01_first_readout.png](screenshots/vio_01_first_readout.png) | VIO after programming: 200 / 200 / 125, 101,828, 20,365,600, status 073, hl, hp |
| [screenshots/vio_02_after_reset.png](screenshots/vio_02_after_reset.png) | `vio_rst = 1`: all counters 0, status 020 |
| [screenshots/vio_03_after_restart.png](screenshots/vio_03_after_restart.png) | reset released, `vio_start = 1`: the same values again |
| [screenshots/vio_04_second_reset.png](screenshots/vio_04_second_reset.png) | second reset: all counters 0, status 020 |
| [screenshots/vio_05_after_second_restart.png](screenshots/vio_05_after_second_restart.png) | after the second restart: the same values again |
| [screenshots/tcl_bitstream_path_and_hash.jpg](screenshots/tcl_bitstream_path_and_hash.jpg) | phone photo of the Tcl console: `certutil -hashfile E:/vivado_pack/build/top_board.bit SHA256` -> `ea0510...d03d5` |
| [photos/setup_zedboard_laptop.jpg](photos/setup_zedboard_laptop.jpg) | the setup: ZedBoard on JTAG (J17), laptop with Hardware Manager showing the VIO values |
| [photos/zedboard_leds_after_run.jpg](photos/zedboard_leds_after_run.jpg) | the board after the run: LD0, LD1, LD3, LD4, LD5 on; LD2 and LD7 off (consistent with status 0x3B; LD6 is the heartbeat) |

The photos were compressed for the repository (2000 px, JPEG quality 82). The originals and a short video are kept
outside git.

The Vivado GUI screenshots of the same build are in [../vivado/](../vivado/).

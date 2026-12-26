# Next steps (v1.0, 2026-12-08)

What is verified now:
- **Simulation.** Every layer of the RTL equals the integer golden model. The whole network equals it on
  2,000 beats (all logits).
- **Vivado.** The build met timing at 66.67 MHz, and the bitstream was written (from the report files).
- **Board.** The 200-beat demo ran on the ZedBoard on 2026-12-08: 200/200 hardware classes equal the golden
  model, read over JTAG/VIO (results/board/README.md).

Not done: Vivado builds for PAR other than 4, post-route simulation, DS2 on hardware, timed latency, measured power.

## A. Done (kept for reference)
- Vivado build on the Vivado PC: `vivado_pack/run_all.bat`, CLOCK_PERIOD 15.0 (details in `vivado_pack/README_RUN_ON_VIVADO_PC.md`).
- Board test: [BOARD_TEST_CHECKLIST.md](BOARD_TEST_CHECKLIST.md) (all key steps done, observed values written in).
- "SANITY CHECK FAILED: DSP48=0 RAMB=16" on the first Vivado run: fixed with per-lane `$readmemh` weight ROMs (see [BUILD_LOG.md](BUILD_LOG.md), 2026-12-06).

## B. Next steps (v1.1 and later)
1. **G6 PAR sweep in Vivado.** The simulation part is done (results/g6/). Build PAR = 1, 2, 8 and 16 and tabulate
   LUT, BRAM, WNS and power against the cycle counts.
2. **Run the new step 2 timing stop once in Vivado** with CLOCK_PERIOD 10.0. It should end with an error.
3. **Post-route timing simulation** of top_board with the SDF, at least for a few beats.
4. **Timing closure for 100 MHz.** The worst path is argmax -> demo histogram in top_board (24 logic levels).
   Add a register stage between the class output and the histogram counters.
5. **Map the INT8 MACs to DSP48E1.** Today they are in LUT/CARRY4.
6. **Stream DS2 beats into the PL.** Use the PS (AXI DMA or AXI-Lite), so DS2 accuracy can be measured on
   hardware instead of 200 stored beats.
7. **Measure on the board.** Wall-clock latency (a cycle counter or the PS timer), and power with a meter on
   the board supply.
8. **Find or re-create the "independent for-loop model, 0 mismatches" log** (scripts/diag/check_golden_scalar.py)
   and save it in results/.

## C. What to say
"The accelerator is verified in simulation. Every layer is bit-identical to an integer golden model that
scores 90.18% on DS2. The Vivado build met timing at 66.67 MHz. On the ZedBoard, the 200-beat demo gave
200/200 classes equal to the golden model. DS2 accuracy, latency and power were not measured on hardware."

Vivado v2023.2 outputs (Vivado build machine, 2026-12-06). The bitstreams are not stored in git;
the 15 ns bitstream and its probes file are attached to the GitHub Release v1.0.

run1_step1_synth_OLD_RTL.log: console capture of step1 with the previous conv_layer_generic.v. Result: Synth 8-311 x100 (+1 summary line), 'Net wrom ... does not have driver' x100, SANITY CHECK FAILED (DSP48=0, RAMB=16). All $readmem files were read successfully. No bitstream was made.

run2_step1_synth_FIXED_RTL.log: step1 on the fixed RTL. synth_design completed successfully, 0 errors, 0 critical warnings, 286 warnings; post-synthesis DSP48=2 RAMB=44 LUT=7243 FF=4575. The step then stopped at the log check on two false positives (echoed Tcl source line 77; vio_0 sl_iport0 8-3848). The check was fixed afterwards. No implementation, no bitstream.

run3_15ns_MET/: logs/, reports/, console text.txt. CLOCK_PERIOD 15.0: timing MET, WNS +0.018 ns, WHS +0.048 ns, 0 failing endpoints; Slice LUTs 6,575 (12.36%), FF 5,316, DSP 2, BRAM tiles 40; power 0.338 W (Vivado estimate). Bitstream top_board.bit SHA-256 EA0510996090E44C9B7185E6F519FFF6D6DEE00E0069CEBB753AFEEF4ECD03D5 (Release asset).

run2_10ns_TIMING_FAIL/: logs/, reports/, console text.txt. CLOCK_PERIOD 10.0: WNS -2.865 ns, timing NOT MET. That run also wrote a bitstream; it is not distributed and must not be used.

rtl_identity_check.txt: SHA-256 proof that vivado_pack/rtl and vivado_pack/mem are byte-identical to the simulated rtl/ and the frozen .mem files.

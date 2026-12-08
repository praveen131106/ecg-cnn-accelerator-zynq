# Vivado GUI screenshots (Vivado 2023.2, 15.0 ns build)

These are screenshots of the same build whose report files are in `../vivado_pc/run3_15ns_MET/reports/`.
The numbers in docs/RESULTS.md come from the report files. These images are visual evidence only.

| File | What it shows |
|---|---|
| vivado_timing_summary_15ns.png | Design Timing Summary: WNS 0.018 ns, WHS 0.048 ns, 0 failing endpoints, "All user specified timing constraints are met" |
| vivado_utilization_15ns.png | Utilization of `top_board`: Slice LUTs 6,575, Slice Registers 5,316, Block RAM tiles 40, DSPs 2, 1 MMCM, 1 BSCANE2 (debug) |
| vivado_power_estimate_15ns.png | Power summary: 0.338 W total on-chip. This is a **Vivado estimate** (vectorless, confidence Medium), **not measured** |
| vivado_schematic_checkpoint.png | top-level schematic of the checkpoint design (672 cells, 9 I/O ports): overview only |

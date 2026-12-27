# A Parameterized RTL CNN Accelerator for Inter-Patient ECG Arrhythmia Classification on Zynq-7020 (ZedBoard)

A parameterized INT8 Verilog accelerator for a 1-D CNN that classifies ECG beats into the 5 AAMI classes
under the strict inter-patient MIT-BIH split. It is bit-exact to an integer golden model, built in Vivado
at 66.67 MHz, and demonstrated on a ZedBoard.

## Results

| Metric | Value | Source |
|---|---|---|
| DS2 accuracy, FP32 model | 89.08% | `results/fp32_reference.txt` |
| DS2 accuracy, INT8 (float activations) | 89.09% | `results/int8_validation.txt` |
| DS2 accuracy, integer golden model (= hardware arithmetic) | 90.18% | `results/linux_logs/golden/g1_eval.txt` |
| RTL vs golden model, 2,000 DS2 beats (simulation) | 0 / 10,000 logit mismatches | `results/g3_win/g3_chunks.log` |
| Clock (timing met) | 66.67 MHz (15.0 ns, WNS +0.018 ns); 100 MHz failed (WNS -2.865 ns) | `results/vivado_pc/run3_15ns_MET/reports/` |
| Slice LUTs | 6,575 (12.36%) | `impl_utilization.rpt` |
| Block RAM tiles | 40 (28.57%) | `impl_utilization.rpt` |
| DSP48E1 | 2 (address multipliers; the MACs are in LUT/CARRY4 fabric) | `impl_utilization.rpt` |
| Cycles per beat (PAR = 4) | 101,828 | simulation, and read back on the board |
| Cycles per beat, PAR = 1 to 16 | 396,758 down to 28,090 (simulation only; just PAR = 4 was built) | `results/g6/summary.csv` |
| Power | 0.338 W, **Vivado estimate** (vectorless) | `impl_power.rpt` |

The integer model's 90.18% is **not a model improvement**. It comes from floor rounding on borderline
beats, and it agrees with the float-activation INT8 model on 97.62% of beats
(`results/linux_logs/golden/g1_eval.txt`, line "golden vs quantize_int8 prediction agreement"). Per-class sensitivity and
PPV (for example SVEB 59.44 / 45.96, VEB 92.98 / 69.39 for the integer model) are in
[docs/RESULTS.md](docs/RESULTS.md).

> **Status (v1.0)**
> - **Ran on a ZedBoard for a 200-beat demo.** The hardware class equals the golden-model class on 200/200 stored
>   DS2 beats, read over JTAG/VIO ([results/board/](results/board/README.md)).
> - **Power is an estimate.** 0.338 W is from Vivado's vectorless power analysis; nothing was measured with a meter.
> - **Time per beat is computed.** 101,828 cycles x 15 ns = 1.527 ms. It was not timed on the board.
> - **Full-DS2 accuracy was not measured on the board.** 90.18% is the integer golden model, which the RTL matches
>   bit-exactly in simulation.

## Repository structure

| Path | Contents |
|---|---|
| `python/` | dataset, training, quantization, weight export, integer golden model |
| `rtl/` | Verilog: `conv_layer_generic.v`, `dense_layer.v`, `argmax5.v`, `network_top.v`, `top_board.v` (+ early prototypes) |
| `tb/` | self-checking testbenches and test vectors generated from the golden model |
| `scripts/` | simulation runners, vector generation, `verify_project.py`, `verify_layer1_golden.py`, Vivado pack builder |
| `vivado_pack/` | self-contained Vivado 2023.2 batch build (Tcl steps 1-3, constraints, RTL and .mem copies) |
| `constraints/` | ZedBoard bring-up constraints |
| `models/`, `weights/`, `data/` | frozen model and INT8 weights (`.npz` files are Release assets, see Frozen data) |
| `results/` | every log and report: simulation, golden model, Vivado, board |
| `evidence/` | PNG renderings of the simulation logs |
| `tools/` | log-to-PNG renderer, lint stubs, Tcl dry-run and log-check tests |
| `docs/` | [RESULTS](docs/RESULTS.md), [HARDWARE_SPEC](docs/HARDWARE_SPEC.md), [BUILD_LOG](docs/BUILD_LOG.md), [BOARD_TEST_CHECKLIST](docs/BOARD_TEST_CHECKLIST.md), [NEXT_STEPS](docs/NEXT_STEPS.md) |

## Parallelism sweep

Same RTL, five widths, every output checked against the golden model in simulation:

| PAR | Cycles per beat | Speed-up over PAR = 1 | Logit mismatches (2,000 beats) |
|---:|---:|---:|---:|
| 1 | 396,758 | 1.00x | 0 / 10,000 |
| 2 | 200,137 | 1.98x | 0 / 10,000 |
| 4 | 101,828 | 3.90x | 0 / 10,000 |
| 8 | 52,647 | 7.54x | 0 / 10,000 |
| 16 | 28,090 | 14.12x | 0 / 10,000 |

These are cycle counts. Clock speed, area and power are known only for PAR = 4.

## Flow

```mermaid
flowchart LR
    A["MIT-BIH (PhysioNet)"] --> B["De Chazal split: DS1 train, DS2 test, RR features"]
    B --> C["Keras 1-D CNN, FP32"]
    C --> D["BN folding, INT8, power-of-two scales"]
    D --> E["Weight .mem files"]
    D --> F["Integer golden model (Python)"]
    E --> G["Verilog RTL, PAR = 4 lanes"]
    F -->|test vectors| H["Icarus testbenches, bit-exact check"]
    G --> H
    G --> I["Vivado 2023.2, 66.67 MHz"]
    I --> J["ZedBoard, 200-beat demo, VIO over JTAG"]
    F -->|expected counts| J
```

## How to reproduce

Run everything from the repository root.

**Environment.** Python 3.10+ and `pip install -r requirements.txt`. TensorFlow >= 2.16 is needed only for
training and `scripts/verify_project.py`. Icarus Verilog 12 is needed for the simulations, and Vivado 2023.2
for the FPGA build. On Windows, `. .\scripts\winenv.ps1` puts Icarus and the local venv on PATH.

**1. Frozen artifacts.** Download the `.npz` files first (see "Frozen data" below), then:
```bash
python frozen_guard.py check          # expect: OK: all 16 frozen files unchanged
```

**2. Data and training (reference only).** These steps regenerate the frozen files and will not reproduce
them byte for byte, so do not run them over the frozen copies.
```bash
python python/download_dataset.py     # MIT-BIH -> data/mitdb/ (not in git)
python python/build_dataset.py        # -> data/processed/ds1.npz, ds2.npz
python python/train_baseline.py       # -> models/baseline_fp32.keras
python python/quantize_int8.py && python python/export_weights.py && python python/calibrate_layer1.py
```

**3. Golden model (numpy only).**
```bash
python python/golden_model.py eval       # DS2 accuracy of the integer model
python python/golden_model.py check_l1   # layer 1 vs the independent layer-1 reference
```

**4. RTL simulation.**
```bash
python scripts/run_sims_win.py              # 14 tests -> results/win/*.log, each ends PASS/FAIL
python scripts/run_g3_win.py                # full 2,000-beat whole-network check (hours, one sim at a time)
python scripts/verify_layer1_golden.py      # original layer-1 RTL vs Python on real DS2 beats
python scripts/verify_project.py            # needs TensorFlow: files, known-bug pattern, accuracy, sims
```

```bash
bash scripts/run_g6_par_sweep.sh            # PAR = 1 2 4 8 16 on 2,000 beats, about 15 min (needs Verilator)
```

**5. Vivado build.** Copy `vivado_pack/` to the machine with Vivado 2023.2 and run `run_all.bat` (or `run_all.sh`).
Details: [vivado_pack/README_RUN_ON_VIVADO_PC.md](vivado_pack/README_RUN_ON_VIVADO_PC.md). The default `CLOCK_PERIOD` is 15.0 ns.

**6. Board.** Program `top_board.bit` and `top_board.ltx` (Release v1.0; check the SHA-256 in `bitstream_sha256.txt`)
with the Vivado Hardware Manager, and read the VIO. Steps and expected values: [docs/BOARD_TEST_CHECKLIST.md](docs/BOARD_TEST_CHECKLIST.md).

### Frozen data

Download `ds1.npz` and `ds2.npz` from the v1.0 Release, place them in `data/processed/`, then run
`frozen_guard.py`. SHA-256 is in `FROZEN_MANIFEST.json`. In the same way, download `rr_norm.npz` into
`data/processed/` and `int8_quantized.npz` into `weights/`. No `.npz` file is stored in git.

```bash
gh release download v1.0 -R praveen131106/ecg-cnn-accelerator-zynq -D data/processed -p ds1.npz -p ds2.npz -p rr_norm.npz
gh release download v1.0 -R praveen131106/ecg-cnn-accelerator-zynq -D weights -p int8_quantized.npz
python frozen_guard.py check
```

Release assets (v1.0): `ds1.npz`, `ds2.npz`, `rr_norm.npz`, `int8_quantized.npz`, `top_board.bit` (15 ns build),
`top_board.ltx`, `bitstream_sha256.txt`.

## Known limitations

- Training and epoch selection used DS1 only. DS2 results were seen between model versions (v1-v4) and influenced the design, so the DS2 accuracy (90.18%, integer model) is an optimistic estimate, not a blind test.
- The 100 MHz bitstream failed timing and is not distributed. Vivado step 2 now stops on negative slack.
- Post-route functional simulation was not run. The PAR sweep was simulated, but only PAR = 4 was built in Vivado.
- The log of the "independent for-loop model, 0 mismatches" check is missing, so that check is UNKNOWN.
- The timing margin at 66.67 MHz is 18 ps. The worst path is the argmax-to-histogram logic in `top_board`.
- Beats come from an on-chip ROM and results are read over JTAG. There is no processing system or AXI streaming path yet.
- The accuracy is not the best published for ECG classification. The contribution is the strict 5-class
  inter-patient evaluation, bit-exact hardware, and open evidence for every number.

Next steps: [docs/NEXT_STEPS.md](docs/NEXT_STEPS.md).

## Data credit

ECG data: MIT-BIH Arrhythmia Database (Moody and Mark, 2001), from PhysioNet (Goldberger et al., 2000).
The raw records are not redistributed here; download them with `python/download_dataset.py`.

- G. B. Moody and R. G. Mark, "The impact of the MIT-BIH Arrhythmia Database," *IEEE Eng. in Medicine and
  Biology*, 20(3):45-50, 2001.
- A. L. Goldberger et al., "PhysioBank, PhysioToolkit, and PhysioNet," *Circulation*, 101(23):e215-e220, 2000.

## Licence

MIT License, Copyright (c) 2026 Praveen Kumar Nayak. See [LICENSE](LICENSE). The licence does not cover the
MIT-BIH data.

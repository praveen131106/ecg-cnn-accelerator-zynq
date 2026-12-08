"""
Layer 1 RTL (rtl/conv_layer1.v, simulated with Icarus) vs python/golden_model.py, directly.

Uses the existing tb/tb_conv_layer1.v harness the same way scripts/verify_layer1_golden.py does
(test_beat_input.mem in, rtl_layer1_out.txt out), on subset rows 0..n-1.

Run from the project root:
    .venv/bin/python scripts/diag/check_l1_rtl_vs_golden.py [n_beats]   (default 20)
"""
import os
import shutil
import subprocess
import sys
import tempfile
import numpy as np

sys.path.insert(0, "python")
import golden_model as g  # noqa: E402

N = int(sys.argv[1]) if len(sys.argv) > 1 else 20
P, q = g.load_params()
rows = [l.split() for l in open("results/subset_indices.txt") if not l.startswith("#")]
idx = np.array([int(r[1]) for r in rows[:N]])
d2 = np.load("data/processed/ds2.npz")
x_int, _ = g.quantize_inputs(d2['X'][idx], d2['R'][idx], q)
gold = g.requant(g.conv_acc(x_int[:, :, None], P['w']['conv1d'], P['bias']['conv1d']), P['shifts']['conv1d'])

run = tempfile.mkdtemp(prefix="l1_vs_golden_")
for f in ("conv1d_weights.mem", "conv1d_bias.mem"):
    shutil.copy(f"weights/mem/{f}", run)
vvp = os.path.join(run, "sim.vvp")
c = subprocess.run(["iverilog", "-o", vvp, "rtl/mac_pe.v", "rtl/conv_layer1.v", "tb/tb_conv_layer1.v"],
                   capture_output=True, text=True)
if c.returncode:
    print(c.stderr)
    sys.exit(1)
bad, tot = 0, 0
for j in range(N):
    with open(os.path.join(run, "test_beat_input.mem"), "w") as f:
        f.writelines(format(int(v) & 0xFF, "02x") + "\n" for v in x_int[j])
    out = os.path.join(run, "rtl_layer1_out.txt")
    if os.path.exists(out):
        os.remove(out)
    subprocess.run(["vvp", vvp], cwd=run, capture_output=True, text=True, timeout=300)
    rtl = np.full((176, 16), -999, dtype=np.int64)
    for line in open(out):
        p = line.split()
        if len(p) == 17:
            rtl[int(p[0])] = [int(v) for v in p[1:]]
    nb = int((rtl != gold[j]).sum())
    bad += nb
    tot += rtl.size
    print(f"subset row {j:3d} (DS2 beat {idx[j]:6d}, class {rows[j][2]}): mismatches {nb}/{rtl.size}")
shutil.rmtree(run, ignore_errors=True)
print(f"L1 RTL vs golden_model: {'PASS' if bad == 0 else 'FAIL'} - {bad} mismatches in {tot} values")
sys.exit(0 if bad == 0 else 1)

#!/usr/bin/env python3
"""
Bit-exact check of the Layer 1 RTL against an independent Python integer
model, using REAL DS2 beats and the SAME .mem files the hardware reads.

What it does, per beat:
  1. quantizes the real beat to INT8 (input shift from weights/layer1_shifts.txt)
  2. writes it as test_beat_input.mem in a scratch run directory
  3. compiles + simulates rtl/conv_layer1.v with Icarus Verilog
  4. recomputes the same layer in plain integer Python
  5. compares all 176 x 16 output values, exactly

Run from anywhere:   python scripts/verify_layer1_golden.py [--beats 4]
Needs: iverilog (apt install iverilog), numpy. Exit code 0 = all matched.
"""

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # project root (this file is in scripts/)
K, N_CH, IN_LEN, OUT_LEN = 5, 16, 180, 176


def read_mem(path, bits):
    """Decode a $readmemh file of two's-complement hex words."""
    vals = []
    with open(path) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            v = int(line, 16)
            if v >= 1 << (bits - 1):
                v -= 1 << bits
            vals.append(v)
    return np.array(vals, dtype=np.int64)


def read_kv(path):
    out = {}
    with open(path) as f:
        for line in f:
            if "=" in line:
                k, v = line.strip().split("=", 1)
                out[k.strip()] = v.strip()
    return out


def golden_layer1(x_int, w, bias, rshift):
    """Pure-integer model of Layer 1: 5-tap conv, +bias, ReLU, >>rshift, saturate."""
    windows = sliding_window_view(x_int.astype(np.int64), K)   # (176, 5)
    acc = windows @ w.astype(np.int64) + bias.astype(np.int64)  # (176, 16)
    acc = np.maximum(acc, 0)
    acc = acc >> rshift
    return np.minimum(acc, 127)


def write_mem8(path, arr):
    with open(path, "w", newline="\n") as f:
        for v in arr:
            f.write(format(int(v) & 0xFF, "02x") + "\n")


def parse_rtl_out(path):
    out = np.full((OUT_LEN, N_CH), -999, dtype=np.int64)
    with open(path) as f:
        for line in f:
            parts = line.split()
            if len(parts) == N_CH + 1:
                out[int(parts[0])] = [int(p) for p in parts[1:]]
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--beats", type=int, default=4,
                    help="how many real DS2 beats to test (one per class first)")
    args = ap.parse_args()

    if shutil.which("iverilog") is None or shutil.which("vvp") is None:
        print("FAIL: iverilog/vvp not found (sudo apt install iverilog)")
        return 2

    need = [
        "weights/mem/conv1d_weights.mem", "weights/mem/conv1d_bias.mem",
        "weights/layer1_shifts.txt", "weights/int8_quantized.npz",
        "data/processed/ds2.npz",
        "rtl/mac_pe.v", "rtl/conv_layer1.v", "tb/tb_conv_layer1.v",
    ]
    missing = [p for p in need if not os.path.exists(os.path.join(ROOT, p))]
    if missing:
        print("FAIL: missing files:", *missing, sep="\n   ")
        return 2

    shifts = read_kv(os.path.join(ROOT, "weights/layer1_shifts.txt"))
    x_shift = int(shifts["input_shift"])
    rshift = int(shifts["right_shift_amount"])

    # The RTL's OUT_SHIFT must equal the calibrated RIGHT-SHIFT AMOUNT
    # (not output_shift - these are different numbers).
    rtl = open(os.path.join(ROOT, "rtl/conv_layer1.v")).read()
    m = re.search(r"parameter\s+OUT_SHIFT\s*=\s*(\d+)", rtl)
    rtl_shift = int(m.group(1)) if m else None
    tbm = re.search(r"OUT_SHIFT\s*=\s*(\d+)",
                    open(os.path.join(ROOT, "tb/tb_conv_layer1.v")).read())
    tb_shift = int(tbm.group(1)) if tbm else None
    print(f"calibrated right_shift_amount = {rshift}   "
          f"rtl OUT_SHIFT = {rtl_shift}   tb OUT_SHIFT = {tb_shift}")
    if not (rtl_shift == rshift == tb_shift):
        print("FAIL: shift mismatch. conv_layer1.v and tb_conv_layer1.v must both use "
              "right_shift_amount from weights/layer1_shifts.txt.")
        return 1

    # What the hardware reads
    w = read_mem(os.path.join(ROOT, "weights/mem/conv1d_weights.mem"), 8).reshape(K, N_CH)
    bias = read_mem(os.path.join(ROOT, "weights/mem/conv1d_bias.mem"), 16)

    # Cross-check the .mem files against the quantized npz they came from
    q = np.load(os.path.join(ROOT, "weights/int8_quantized.npz"))
    ok_w = np.array_equal(w, q["conv1d_w"][:, 0, :].astype(np.int64))
    acc_shift = x_shift + int(q["conv1d_shift"])
    ok_b = np.array_equal(
        bias, np.round(q["conv1d_bias"] * (2.0 ** acc_shift)).astype(np.int64))
    print(f".mem weights match npz: {ok_w}   .mem bias matches npz: {ok_b}")
    if not (ok_w and ok_b):
        print("FAIL: exported .mem files do not match int8_quantized.npz")
        return 1

    d2 = np.load(os.path.join(ROOT, "data/processed/ds2.npz"))
    X, y = d2["X"], d2["y"]

    # one beat per class first (N, SVEB, VEB, F), then fill up with the next beats
    picks = []
    for cls in (0, 1, 2, 3):
        idx = np.where(y == cls)[0]
        if len(idx):
            picks.append(int(idx[0]))
    for i in range(len(y)):
        if len(picks) >= args.beats:
            break
        if i not in picks:
            picks.append(i)
    picks = picks[:args.beats]

    classes = ["N", "SVEB", "VEB", "F", "Q"]
    run = tempfile.mkdtemp(prefix="layer1_sim_")
    shutil.copy(os.path.join(ROOT, "weights/mem/conv1d_weights.mem"), run)
    shutil.copy(os.path.join(ROOT, "weights/mem/conv1d_bias.mem"), run)

    vvp = os.path.join(run, "sim.vvp")
    comp = subprocess.run(
        ["iverilog", "-o", vvp,
         os.path.join(ROOT, "rtl/mac_pe.v"),
         os.path.join(ROOT, "rtl/conv_layer1.v"),
         os.path.join(ROOT, "tb/tb_conv_layer1.v")],
        capture_output=True, text=True)
    if comp.returncode != 0:
        print("FAIL: compile error\n", comp.stderr)
        return 1

    all_ok = True
    for i in picks:
        x_int = np.clip(np.round(X[i] * (2.0 ** x_shift)), -128, 127).astype(np.int64)
        write_mem8(os.path.join(run, "test_beat_input.mem"), x_int)
        if os.path.exists(os.path.join(run, "rtl_layer1_out.txt")):
            os.remove(os.path.join(run, "rtl_layer1_out.txt"))

        r = subprocess.run(["vvp", vvp], cwd=run, capture_output=True,
                           text=True, timeout=300)
        tb_pass = "PASS" in r.stdout and "FAIL" not in r.stdout

        rtl_out = parse_rtl_out(os.path.join(run, "rtl_layer1_out.txt"))
        gold = golden_layer1(x_int, w, bias, rshift)
        n_bad = int((rtl_out != gold).sum())

        sat = 100.0 * float((gold == 127).mean())
        zero = 100.0 * float((gold == 0).mean())
        ok = tb_pass and n_bad == 0
        all_ok &= ok
        print(f"beat {i:6d} (class {classes[int(y[i])]:>4}): "
              f"RTL-vs-Python mismatches = {n_bad}/{OUT_LEN * N_CH}  "
              f"tb self-check={'PASS' if tb_pass else 'FAIL'}  "
              f"[outputs: {zero:4.1f}% zero, {sat:4.1f}% saturated]  "
              f"{'OK' if ok else 'FAILED'}")
        if sat > 30 or zero > 99:
            print("   WARNING: output is mostly saturated/zero - the shift may be "
                  "wrong for this data, which would make this test uninformative.")

    shutil.rmtree(run, ignore_errors=True)
    print("\nLAYER 1 GOLDEN CHECK:", "PASS - RTL matches the Python integer model exactly"
          if all_ok else "FAIL")
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())

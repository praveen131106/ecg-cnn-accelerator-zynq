#!/usr/bin/env python3
"""
verify_project.py - does this project actually run on THIS machine?

Run from the project root:
    python scripts/verify_project.py            # everything that can be checked here
    python scripts/verify_project.py --full     # also regenerate weights in a scratch copy
                                        #   and confirm they match byte-for-byte
    python scripts/verify_project.py --skip-model   # skip the TensorFlow checks

Each check prints PASS / FAIL / WARN / SKIP / INFO. Exit code 0 only if
nothing FAILED. It never modifies your project files (--full works in a
temporary copy).

Reference numbers below are the frozen v4 model's DS2 inter-patient results
recorded in results/fp32_reference.txt. Small cross-machine floating-point
differences are expected, so the model check uses a tolerance, not equality.
"""

import argparse
import hashlib
import importlib
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # project root (this file is in scripts/)
RESULTS = []          # (status, name, detail)


def rec(status, name, detail=""):
    RESULTS.append((status, name, detail))
    tag = {"PASS": "[PASS]", "FAIL": "[FAIL]", "WARN": "[WARN]",
           "SKIP": "[SKIP]", "INFO": "[INFO]"}[status]
    print(f"{tag} {name}" + (f" - {detail}" if detail else ""))


def p(*parts):
    return os.path.join(ROOT, *parts)


# ----------------------------------------------------------------- 1. system
def check_system():
    v = sys.version_info
    rec("INFO", "platform", f"{platform.system()} {platform.release()} / "
                            f"Python {v.major}.{v.minor}.{v.micro}")
    if (v.major, v.minor) < (3, 10):
        rec("FAIL", "python version", "need Python >= 3.10 (project was built on 3.12)")
    else:
        rec("PASS", "python version")
    if os.path.isdir(p("venv", "Scripts")):
        rec("WARN", "copied Windows venv found",
            "venv/ is Windows-only and unusable here; ignore or delete it. "
            "create .venv instead: python3 -m venv .venv && .venv/bin/pip install -r requirements.txt")


def check_packages(skip_model):
    mods = ["numpy", "scipy", "sklearn", "wfdb", "matplotlib", "pandas"]
    if not skip_model:
        mods.append("tensorflow")
    for m in mods:
        try:
            mod = importlib.import_module(m)
            rec("PASS", f"import {m}", getattr(mod, "__version__", ""))
        except Exception as e:                       # noqa: BLE001
            rec("FAIL", f"import {m}", f"{type(e).__name__}: {str(e)[:80]}")


# ------------------------------------------------------------------ 2. files
REQUIRED = [
    "python/build_dataset.py", "python/train_baseline.py",
    "python/quantize_int8.py", "python/export_weights.py",
    "python/calibrate_layer1.py",
    "models/baseline_fp32.keras",
    "data/processed/ds1.npz", "data/processed/ds2.npz",
    "data/processed/rr_norm.npz",
    "weights/int8_quantized.npz", "weights/layer1_shifts.txt",
    "weights/mem/conv1d_weights.mem", "weights/mem/conv1d_bias.mem",
    "results/fp32_reference.txt",
    "rtl/mac_pe.v", "rtl/conv_layer1.v",
    "tb/tb_mac_pe.v", "tb/tb_conv_layer1.v",
]
OPTIONAL = [
    ("data/mitdb", "raw MIT-BIH records (only needed to rebuild the dataset; "
                   "re-downloadable with: python -c \"import wfdb; "
                   "wfdb.dl_database('mitdb', dl_dir='data/mitdb')\")"),
    ("rtl/mac_array_2x2.v", "2x2 array"), ("tb/tb_mac_array_2x2.v", "2x2 array testbench"),
    ("rtl/blink.v", "board bring-up design"), ("constraints/zedboard_bringup.xdc", "bring-up constraints"),
]


def check_files():
    miss = [f for f in REQUIRED if not os.path.exists(p(f))]
    if miss:
        rec("FAIL", "required project files", f"{len(miss)} missing: " + ", ".join(miss))
    else:
        rec("PASS", "required project files", f"all {len(REQUIRED)} present")
    for f, why in OPTIONAL:
        if not os.path.exists(p(f)):
            rec("WARN", f"optional: {f}", why)


# ------------------------------------------------------------- 3. data/weights
def check_data():
    try:
        import numpy as np
        d1, d2 = np.load(p("data/processed/ds1.npz")), np.load(p("data/processed/ds2.npz"))
        n1, n2 = len(d1["y"]), len(d2["y"])
        ok = (n1, n2) == (51010, 49698)
        rec("PASS" if ok else "FAIL", "DS1/DS2 beat counts",
            f"DS1={n1} DS2={n2} (expected 51010 / 49698)")
        counts = [int((d2["y"] == c).sum()) for c in range(5)]
        rec("PASS" if counts == [44246, 1837, 3220, 388, 7] else "FAIL",
            "DS2 class counts", f"N,S,V,F,Q = {counts} (expected 44246,1837,3220,388,7)")
        overlap = set(np.unique(d1["rec"])) & set(np.unique(d2["rec"]))
        rec("PASS" if not overlap else "FAIL", "inter-patient split (no shared patients)",
            f"overlap={sorted(overlap)}" if overlap else "")
    except Exception as e:                           # noqa: BLE001
        rec("FAIL", "dataset check", f"{type(e).__name__}: {e}")


MEM_COUNTS = {"conv1d": 80, "conv1d_1": 2560, "conv1d_2": 3072,
              "dense": 20480, "dense_1": 64, "dense_2": 240}


def check_weights():
    try:
        import numpy as np
        q = np.load(p("weights/int8_quantized.npz"))
        bad = []
        for name, n in MEM_COUNTS.items():
            path = p("weights/mem", f"{name}_weights.mem")
            if not os.path.exists(path):
                bad.append(f"{name}: file missing")
                continue
            vals = [int(l, 16) for l in open(path).read().split()]
            vals = [v - 256 if v >= 128 else v for v in vals]
            if len(vals) != n:
                bad.append(f"{name}: {len(vals)} entries, expected {n}")
            elif vals != q[f"{name}_w"].flatten().astype(int).tolist():
                bad.append(f"{name}: .mem does not match int8_quantized.npz")
        rec("FAIL" if bad else "PASS", "weight .mem files (6 layers, 26,496 values)",
            "; ".join(bad) if bad else "counts and values match the quantized npz")
    except Exception as e:                           # noqa: BLE001
        rec("FAIL", "weight check", f"{type(e).__name__}: {e}")


def check_crlf():
    n = 0
    for sub in ("weights/mem", "rtl", "tb"):
        d = p(sub)
        if os.path.isdir(d):
            for f in os.listdir(d):
                if f.endswith((".mem", ".v")) and b"\r\n" in open(os.path.join(d, f), "rb").read():
                    n += 1
    if n:
        rec("INFO", "Windows line endings", f"{n} files use CRLF - harmless: "
                                           "Icarus Verilog reads them fine")


# ---------------------------------------------------------------- 4. the model
EXPECTED = {"acc": 89.08, "sens": {0: 90.92, 1: 50.84, 2: 93.26},
            "ppv": {1: 45.81, 2: 66.94}}


def check_model():
    try:
        import numpy as np
        from tensorflow import keras
    except Exception as e:                           # noqa: BLE001
        rec("SKIP", "model reproduction", f"TensorFlow unavailable ({e})")
        return
    try:
        model = keras.models.load_model(p("models/baseline_fp32.keras"))
        rec("PASS", "load models/baseline_fp32.keras")
        d2 = np.load(p("data/processed/ds2.npz"))
        rn = np.load(p("data/processed/rr_norm.npz"))
        Rn = (np.clip(d2["R"], float(rn["rr_min"]), float(rn["rr_max"]))
              - rn["mean"]) / rn["std"]
        pred = model.predict([d2["X"][..., None], Rn], batch_size=512,
                             verbose=0).argmax(axis=1)
        y = d2["y"]
        acc = 100.0 * float((pred == y).mean())
        msgs, ok = [f"overall {acc:.2f}% (ref {EXPECTED['acc']})"], True
        ok &= abs(acc - EXPECTED["acc"]) <= 0.20
        for c, ref in EXPECTED["sens"].items():
            s = 100.0 * float((pred[y == c] == c).mean())
            ok &= abs(s - ref) <= 0.60
            msgs.append(f"sens[{'NSV'[c]}] {s:.2f} (ref {ref})")
        for c, ref in EXPECTED["ppv"].items():
            m = pred == c
            ppv = 100.0 * float((y[m] == c).mean()) if m.any() else 0.0
            ok &= abs(ppv - ref) <= 0.60
            msgs.append(f"ppv[{'NSV'[c]}] {ppv:.2f} (ref {ref})")
        rec("PASS" if ok else "FAIL", "frozen model reproduces DS2 inter-patient results",
            "; ".join(msgs))
    except Exception as e:                           # noqa: BLE001
        rec("FAIL", "model reproduction", f"{type(e).__name__}: {str(e)[:200]}")


def md5(path):
    return hashlib.md5(open(path, "rb").read()).hexdigest()


def check_full_regeneration():
    """Regenerate quantized weights + .mem files in a scratch copy and compare."""
    tmp = tempfile.mkdtemp(prefix="regen_")
    try:
        for d in ("python", "models", "data/processed"):
            shutil.copytree(p(d), os.path.join(tmp, d))
        os.makedirs(os.path.join(tmp, "weights"), exist_ok=True)
        os.makedirs(os.path.join(tmp, "results"), exist_ok=True)
        for script in ("quantize_int8.py", "export_weights.py"):
            r = subprocess.run([sys.executable, os.path.join("python", script)],
                               cwd=tmp, capture_output=True, text=True)
            if r.returncode != 0:
                rec("FAIL", f"regenerate: {script}", r.stderr[-200:])
                return
        diffs = [n for n in MEM_COUNTS
                 if md5(os.path.join(tmp, "weights/mem", f"{n}_weights.mem"))
                 != md5(p("weights/mem", f"{n}_weights.mem"))]
        rec("FAIL" if diffs else "PASS",
            "regenerated weights == your frozen weights (byte-for-byte)",
            ("differ: " + ", ".join(diffs)) if diffs else
            "quantize_int8.py + export_weights.py reproduce all 6 .mem files here")
    except Exception as e:                           # noqa: BLE001
        rec("FAIL", "full regeneration", f"{type(e).__name__}: {e}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# -------------------------------------------------------------- 5. RTL / sim
def run_tb(name, sources, tb):
    tmp = tempfile.mkdtemp(prefix="tb_")
    try:
        vvp = os.path.join(tmp, "sim.vvp")
        c = subprocess.run(["iverilog", "-o", vvp] + [p(s) for s in sources] + [p(tb)],
                           capture_output=True, text=True)
        if c.returncode != 0:
            rec("FAIL", name, "compile error: " + c.stderr[:160])
            return
        r = subprocess.run(["vvp", vvp], cwd=tmp, capture_output=True, text=True, timeout=300)
        out = r.stdout
        ok = "PASS" in out and "FAIL" not in out
        last = [l for l in out.splitlines() if "PASS" in l or "FAIL" in l]
        rec("PASS" if ok else "FAIL", name, last[-1].strip() if last else "no PASS line printed")
    except subprocess.TimeoutExpired:
        rec("FAIL", name, "simulation timed out")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def check_rtl():
    pe = p("rtl", "mac_pe.v")
    if os.path.exists(pe):
        src = open(pe).read()
        if re.search(r"\{\s*ACC_W\s*\{\s*1'b0\s*\}\s*\}", src):
            rec("FAIL", "mac_pe.v is the STALE buggy version",
                "uses {ACC_W{1'b0}} inside a ternary: concatenation is always unsigned, "
                "so negative products are zero-extended. Replace with the fixed file "
                "(acc <= valid ? prod : 0;)")
        else:
            rec("PASS", "mac_pe.v has the signed-arithmetic fix")
    if shutil.which("iverilog") is None:
        rec("SKIP", "RTL simulations", "iverilog not installed (sudo apt install iverilog)")
        return
    run_tb("sim: mac_pe testbench", ["rtl/mac_pe.v"], "tb/tb_mac_pe.v")
    if os.path.exists(p("rtl/mac_array_2x2.v")) and os.path.exists(p("tb/tb_mac_array_2x2.v")):
        run_tb("sim: 2x2 MAC array testbench",
               ["rtl/mac_pe.v", "rtl/mac_array_2x2.v"], "tb/tb_mac_array_2x2.v")
    g = subprocess.run([sys.executable, p("scripts", "verify_layer1_golden.py")],
                       capture_output=True, text=True)
    tail = [l for l in g.stdout.splitlines() if l.strip()][-1:] or [g.stderr[-120:]]
    rec("PASS" if g.returncode == 0 else "FAIL",
        "Layer 1 RTL vs Python integer model on real DS2 beats", tail[0].strip())


def check_vivado():
    v = shutil.which("vivado")
    rec("INFO", "Vivado", v if v else
        "not found - fine. Vivado is only needed for synthesis/implementation/bitstream, "
        "not for any check above")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--full", action="store_true")
    ap.add_argument("--skip-model", action="store_true")
    a = ap.parse_args()

    print(f"Verifying project at {ROOT}\n")
    check_system()
    check_packages(a.skip_model)
    check_files()
    check_data()
    check_weights()
    check_crlf()
    if a.skip_model:
        rec("SKIP", "model reproduction", "--skip-model")
    else:
        check_model()
    if a.full:
        check_full_regeneration()
    check_rtl()
    check_vivado()

    n = {k: sum(1 for r in RESULTS if r[0] == k) for k in ("PASS", "FAIL", "WARN", "SKIP")}
    print(f"\n==== SUMMARY: {n['PASS']} passed, {n['FAIL']} failed, "
          f"{n['WARN']} warnings, {n['SKIP']} skipped ====")
    for s, name, d in RESULTS:
        if s == "FAIL":
            print(f"  FAILED: {name} - {d}")
    sys.exit(1 if n["FAIL"] else 0)


if __name__ == "__main__":
    main()

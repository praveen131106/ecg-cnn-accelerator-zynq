#!/usr/bin/env python3
"""
run_sims_win.py - run every self-checking simulation ONE AT A TIME (this PC shuts down
under heavy parallel load), save each log to results/win/<name>.log and render each log
to evidence/<name>.png with tools/log_to_png.py.

    . .\\scripts\\winenv.ps1            (puts iverilog/vvp/git/.venv-win on PATH)
    python scripts/run_sims_win.py            # all
    python scripts/run_sims_win.py conv2 g3lite   # only some

Prints a PASS/FAIL table at the end. A test counts as PASS only if its log contains
"PASS" and no "FAIL". Logs start with the exact commands that produced them.
"""
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
PY = sys.executable
LOGDIR, EVDIR, BUILD = "results/win", "evidence", "build"
for d in (LOGDIR, EVDIR, BUILD):
    os.makedirs(d, exist_ok=True)

GEN = ["rtl/conv_layer_generic.v"]
LAYER = GEN + ["tb/tb_layer_common.v"]
IV = ["iverilog", "-g2012", "-I", "rtl", "-I", "results/demo"]


def sim(name, srcs, top=None, params=()):
    vvp = f"{BUILD}/{name}.vvp"
    comp = IV + (["-s", top] if top else []) + [f"-P{top}.{p}" for p in params] + ["-o", vvp] + srcs
    return [comp, ["vvp", "-n", vvp]]


TESTS = {
    "tb_mac_pe": sim("tb_mac_pe", ["rtl/mac_pe.v", "tb/tb_mac_pe.v"]),
    "tb_mac_array_2x2": sim("tb_mac_array_2x2", ["rtl/mac_pe.v", "rtl/mac_array_2x2.v", "tb/tb_mac_array_2x2.v"]),
    # layer 1: the original hand-written conv_layer1.v + tb_conv_layer1.v on real DS2 beats,
    # checked against an independent Python integer model (runs tb_conv_layer1 inside)
    "layer1_golden_rtl": [[PY, "scripts/verify_layer1_golden.py", "--beats", "8"]],
    # layer 1 of the whole-network golden model == the verified layer-1 reference
    "golden_check_l1": [[PY, "python/golden_model.py", "check_l1"]],
    "tb_conv1g": sim("tb_conv1g", LAYER + ["tb/tb_conv1g.v"], "tb_conv1g"),
    "tb_conv2": sim("tb_conv2", LAYER + ["tb/tb_conv2.v"], "tb_conv2"),
    "tb_conv3": sim("tb_conv3", LAYER + ["tb/tb_conv3.v"], "tb_conv3"),
    "tb_dense": sim("tb_dense", LAYER + ["rtl/dense_layer.v", "tb/tb_dense.v"], "tb_dense"),
    "tb_dense_rr": sim("tb_dense_rr", LAYER + ["rtl/dense_layer.v", "tb/tb_dense_rr.v"], "tb_dense_rr"),
    "tb_concat": sim("tb_concat", GEN + ["rtl/dense_layer.v", "tb/tb_concat.v"], "tb_concat"),
    "tb_dense2_argmax": sim("tb_dense2_argmax", GEN + ["rtl/dense_layer.v", "rtl/argmax5.v",
                                                       "tb/tb_dense2_argmax.v"], "tb_dense2_argmax"),
    # G3-lite: whole network, first 20 rows of the fixed subset
    "g3lite_network_20": sim("g3lite_network_20",
                             GEN + ["rtl/dense_layer.v", "rtl/argmax5.v", "rtl/network_top.v", "tb/tb_network.v"],
                             "tb_network", ["PAR=4", "ROW0=0", "NB=20",
                                            'OUTFILE="results/win/g3lite_rtl_out.txt"']),
    # static pre-flight: no non-constant statements in initial blocks (Vivado ignores them)
    "lint_initial_blocks": [[PY, "scripts/lint_initial_blocks.py", "rtl/conv_layer_generic.v",
                             "rtl/dense_layer.v", "rtl/argmax5.v", "rtl/network_top.v", "rtl/top_board.v"]],
    "tb_top_board": sim("tb_top_board",
                        GEN + ["rtl/dense_layer.v", "rtl/argmax5.v", "rtl/network_top.v",
                               "rtl/top_board.v", "tb/tb_top_board.v"], "tb_top_board"),
}


def run(name):
    log = f"{LOGDIR}/{name}.log"
    t0 = time.time()
    with open(log, "w", newline="\n") as fh:
        for cmd in TESTS[name]:
            fh.write("command: " + " ".join(cmd) + "\n")
        fh.write("\n")
        fh.flush()
        ok_rc = True
        for cmd in TESTS[name]:
            r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            fh.write(r.stdout)
            if r.returncode != 0:
                fh.write(f"[exit code {r.returncode}]\n")
                ok_rc = False
                break
        fh.write(f"\n[wall time {time.time() - t0:.1f} s, run on Windows {time.strftime('%Y-%m-%d %H:%M:%S')}]\n")
    text = open(log).read()
    ok = ok_rc and "PASS" in text and "FAIL" not in text
    subprocess.run([PY, "tools/log_to_png.py", "--log", log, "--out", f"{EVDIR}/{name}.png",
                    "--title", f"{name} - simulation result (Icarus Verilog, Windows)",
                    "--cmd", " ; ".join(" ".join(c) for c in TESTS[name])[:600]],
                   stdout=subprocess.DEVNULL)
    summary = [l for l in text.splitlines() if "PASS" in l or "FAIL" in l]
    return ok, (summary[-1].strip() if summary else "no PASS/FAIL line"), time.time() - t0


if __name__ == "__main__":
    names = sys.argv[1:] or list(TESTS)
    rows = []
    for n in names:
        print(f"running {n} ...", flush=True)
        ok, line, dt = run(n)
        rows.append((n, ok, line, dt))
        print(f"  {'PASS' if ok else 'FAIL'}  ({dt:.0f} s)  {line[:150]}", flush=True)
    print("\n==== SUMMARY ====")
    for n, ok, line, dt in rows:
        print(f"{'PASS' if ok else 'FAIL':4s}  {n:20s} {line[:110]}")
    sys.exit(0 if all(r[1] for r in rows) else 1)

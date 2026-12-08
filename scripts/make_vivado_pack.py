#!/usr/bin/env python3
"""
make_vivado_pack.py - (re)build the copyable parts of vivado_pack/ from the verified repo files.

Copies (overwrites) inside vivado_pack/:
  rtl/            the synthesizable RTL of the board design (exactly the files the testbenches use)
  rtl_templates/  net_params.vh + demo_params.vh with every .mem path rewritten to "mem/<file>"
                  (pack-relative; step1_synth.tcl turns them into absolute paths before synthesis)
  mem/            every .mem file those headers reference (weights, 32-bit biases, demo ROM)
  sim/            tb_top_board.v, so the pack can re-check itself with Icarus (sim/run_sim.bat|.sh)
  MANIFEST.txt    SHA-256 of every file above
Hand-written pack files (scripts/, constraints/, run_all.*, README) are not touched.

Run from the project root:   python scripts/make_vivado_pack.py
"""
import hashlib
import os
import re
import shutil

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
PACK = "vivado_pack"
RTL = ["rtl/conv_layer_generic.v", "rtl/dense_layer.v", "rtl/argmax5.v",
       "rtl/network_top.v", "rtl/top_board.v"]
HEADERS = ["rtl/net_params.vh", "results/demo/demo_params.vh"]

for sub in ("rtl", "rtl_templates", "mem", "sim"):
    shutil.rmtree(os.path.join(PACK, sub), ignore_errors=True)
    os.makedirs(os.path.join(PACK, sub))

for f in RTL:
    shutil.copy(f, os.path.join(PACK, "rtl"))

mems = []
for h in HEADERS:
    txt = open(h).read()
    for p in re.findall(r'"([^"]+\.mem)"', txt):
        if not os.path.exists(p):
            raise SystemExit(f"{h} references {p}, which does not exist")
        mems.append(p)
        txt = txt.replace(f'"{p}"', f'"mem/{os.path.basename(p)}"')
    open(os.path.join(PACK, "rtl_templates", os.path.basename(h)), "w", newline="\n").write(txt)

names = [os.path.basename(m) for m in mems]
assert len(set(names)) == len(names), "two .mem files have the same name"
for m in mems:
    shutil.copy(m, os.path.join(PACK, "mem"))

shutil.copy("tb/tb_top_board.v", os.path.join(PACK, "sim"))
SIMSRC = " ".join(f"rtl/{os.path.basename(f)}" for f in RTL) + " sim/tb_top_board.v"
open(os.path.join(PACK, "sim", "run_sim.bat"), "w", newline="\r\n").write(
    "@echo off\r\nrem Optional self-check of the pack with Icarus Verilog (5-10 minutes). Run from vivado_pack\\.\r\n"
    "cd /d \"%~dp0..\"\r\nif not exist build mkdir build\r\n"
    f"iverilog -g2012 -I rtl_templates -o build/tb_top_board.vvp {SIMSRC} || exit /b 1\r\n"
    "vvp -n build/tb_top_board.vvp\r\n")
open(os.path.join(PACK, "sim", "run_sim.sh"), "w", newline="\n").write(
    "#!/usr/bin/env bash\n# Optional self-check of the pack with Icarus Verilog (5-10 minutes).\n"
    "set -e\ncd \"$(dirname \"$0\")/..\"\nmkdir -p build\n"
    f"iverilog -g2012 -I rtl_templates -o build/tb_top_board.vvp {SIMSRC}\n"
    "vvp -n build/tb_top_board.vvp\n")

lines = []
for d in ("rtl", "rtl_templates", "mem", "sim"):
    for f in sorted(os.listdir(os.path.join(PACK, d))):
        p = os.path.join(PACK, d, f)
        lines.append(f"{hashlib.sha256(open(p, 'rb').read()).hexdigest()}  {d}/{f}")
open(os.path.join(PACK, "MANIFEST.txt"), "w", newline="\n").write(
    "# SHA-256 of the generated pack files (made by scripts/make_vivado_pack.py)\n" + "\n".join(lines) + "\n")
print(f"vivado_pack refreshed: {len(RTL)} RTL files, {len(mems)} .mem files")
for l in lines:
    print("  " + l[66:])

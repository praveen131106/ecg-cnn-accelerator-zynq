"""Full G3 on Windows: whole network (tb_network, PAR=4) on all 2,000 subset rows,
in 20 chunks of 100 rows, ONE simulation at a time.

    . .\\scripts\\winenv.ps1
    python scripts/run_g3_win.py          # resumes: chunks already in the summary log are skipped

After each chunk its result line is appended to results/g3_win/g3_chunks.log and flushed to
disk, so a shutdown loses at most the chunk that was running. Per-chunk logs and RTL outputs:
results/g3_win/chunk_<ROW0>.log / rtl_out_<ROW0>.txt. Run again to finish; at the end a total
line is appended. Nothing here changes a test or a threshold: tb_network's own checks decide.
"""
import os
import re
import subprocess
import sys
import time

CHUNK, NTOT, PAR = 100, 2000, 4
OUT = "results/g3_win"
BUILD = "build/win"
SUMMARY = f"{OUT}/g3_chunks.log"
SRCS = ["rtl/conv_layer_generic.v", "rtl/dense_layer.v", "rtl/argmax5.v",
        "rtl/network_top.v", "tb/tb_network.v"]
LINE_RE = re.compile(r"network PAR=\d+ rows (\d+)-(\d+): (\d+) beats, (\d+) logits checked, "
                     r"logit mismatches (\d+), class mismatches (\d+), beats not identical (\d+), "
                     r"cycles/beat min (\d+) max (\d+) -> (PASS|FAIL)")


def append(line):
    with open(SUMMARY, "a", newline="\n") as fh:
        fh.write(line + "\n")
        fh.flush()
        os.fsync(fh.fileno())
    print(line, flush=True)


def done_chunks():
    if not os.path.exists(SUMMARY):
        return {}
    res = {}
    for ln in open(SUMMARY):
        m = re.match(r"chunk ROW0=(\d+) .*-> (PASS|FAIL)", ln)
        if m:
            res[int(m.group(1))] = ln.strip()
    return res


def run_chunk(r0):
    log = f"{OUT}/chunk_{r0:04d}.log"
    vvp = f"{BUILD}/g3_chunk_{r0:04d}.vvp"
    comp = ["iverilog", "-g2012", "-I", "rtl", "-s", "tb_network", f"-Ptb_network.PAR={PAR}",
            f"-Ptb_network.ROW0={r0}", f"-Ptb_network.NB={CHUNK}",
            f'-Ptb_network.OUTFILE="{OUT}/rtl_out_{r0:04d}.txt"', "-o", vvp] + SRCS
    t0 = time.time()
    with open(log, "w", newline="\n") as fh:
        for cmd in (comp, ["vvp", "-n", vvp]):
            fh.write("command: " + " ".join(cmd) + "\n")
            fh.flush()
            r = subprocess.run(cmd, stdout=fh, stderr=subprocess.STDOUT)
            if r.returncode != 0:
                fh.write(f"[exit code {r.returncode}]\n")
                break
        fh.write(f"[wall time {time.time() - t0:.1f} s, {time.strftime('%Y-%m-%d %H:%M:%S')}]\n")
    try:
        os.remove(vvp)
    except OSError:
        pass
    text = open(log).read()
    m = LINE_RE.search(text)
    if not m or "FAIL" in text.replace(m.group(0), ""):
        return f"chunk ROW0={r0} rows {r0}-{r0 + CHUNK - 1}: no valid result line (see {log}) -> FAIL", None
    (a, b, nb, nl, lm, cm, ni, cmin, cmax, verdict) = m.groups()
    line = (f"chunk ROW0={r0} rows {a}-{b}: beats {nb}, logits {nl}, logit_mis {lm}, class_mis {cm}, "
            f"not_identical {ni}, cyc_min {cmin}, cyc_max {cmax}, wall {time.time() - t0:.0f}s "
            f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] -> {verdict}")
    return line, tuple(int(x) for x in (nb, nl, lm, cm, ni, cmin, cmax))


def main():
    os.makedirs(OUT, exist_ok=True)
    os.makedirs(BUILD, exist_ok=True)
    have = done_chunks()
    if not have:
        append(f"# G3 full run, tb_network PAR={PAR}, {NTOT} rows in chunks of {CHUNK}, one simulation "
               f"at a time, started {time.strftime('%Y-%m-%d %H:%M:%S')} (Windows, Icarus)")
    for r0 in range(0, NTOT, CHUNK):
        if r0 in have:
            print("skip (already logged):", have[r0])
            continue
        line, _ = run_chunk(r0)
        append(line)
    # totals from the summary log only (what was actually recorded)
    have = done_chunks()
    tot = dict(beats=0, logits=0, logit_mis=0, class_mis=0, not_identical=0)
    cmin, cmax, npass = None, None, 0
    for r0 in range(0, NTOT, CHUNK):
        ln = have.get(r0, "")
        m = re.search(r"beats (\d+), logits (\d+), logit_mis (\d+), class_mis (\d+), not_identical (\d+), "
                      r"cyc_min (\d+), cyc_max (\d+)", ln)
        if ln.endswith("PASS"):
            npass += 1
        if m:
            v = [int(x) for x in m.groups()]
            for k, x in zip(tot, v[:5]):
                tot[k] += x
            cmin = v[5] if cmin is None else min(cmin, v[5])
            cmax = v[6] if cmax is None else max(cmax, v[6])
    nchunks = NTOT // CHUNK
    ok = npass == nchunks and tot["beats"] == NTOT and tot["logit_mis"] == 0 and tot["class_mis"] == 0 \
        and tot["not_identical"] == 0
    append(f"TOTAL G3: chunks PASS {npass}/{nchunks}, beats {tot['beats']}/{NTOT}, logits {tot['logits']}, "
           f"logit mismatches {tot['logit_mis']}, class mismatches {tot['class_mis']}, "
           f"beats not identical {tot['not_identical']}, cycles/beat min {cmin} max {cmax} "
           f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] -> {'PASS' if ok else 'FAIL'}")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()

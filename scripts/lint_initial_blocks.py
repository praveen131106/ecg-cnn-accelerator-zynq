#!/usr/bin/env python3
"""lint_initial_blocks.py - static pre-flight for Vivado ROM inference.

Vivado 2023.2 IGNORES assignments in an `initial` block whose value is not a constant
(warning Synth 8-311), e.g. copying one array into another in a loop. Icarus accepts them, so
simulation passes while the synthesized ROM is undriven. This happened once (conv_layer_generic
wrom, 2026-12-06). This lint fails if any `initial` block in the given files contains:
  - a `for` / `while` / `repeat` loop, or
  - an assignment that reads or writes an indexed (array) element: `x[...] = ...` or `... = y[...]`.
Allowed: $readmemh / $readmemb calls and plain constant scalar assignments.

    python scripts/lint_initial_blocks.py rtl/*.v          (exit 1 on any finding)
The same rule is implemented in Tcl in vivado_pack/scripts/step1_synth.tcl.
"""
import re
import sys


def strip_comments(t):
    t = re.sub(r"/\*.*?\*/", lambda m: "\n" * m.group(0).count("\n"), t, flags=re.S)
    return re.sub(r"//[^\n]*", "", t)


def initial_blocks(t):
    """yield (line, body) for every initial block (begin..end matched by word count, or 1 statement)."""
    for m in re.finditer(r"\binitial\b", t):
        rest = t[m.end():]
        line = t.count("\n", 0, m.start()) + 1
        b = re.match(r"\s*begin\b", rest)
        if b:
            depth, pos = 0, 0
            for w in re.finditer(r"\b(begin|end)\b", rest):
                depth += 1 if w.group(1) == "begin" else -1
                if depth == 0:
                    pos = w.end()
                    break
            yield line, rest[:pos]
        else:
            yield line, rest[:rest.find(";") + 1]


BAD = [(re.compile(r"\b(for|while|repeat)\s*\("), "loop in initial block"),
       (re.compile(r"\w+\s*\[[^\]]*\]\s*(\[[^\]]*\]\s*)?<?=(?!=)"), "assignment to an indexed element"),
       (re.compile(r"(?<![<>=!])=(?!=)[^;]*\w+\s*\["), "assignment from an indexed element")]


def lint(path):
    t = strip_comments(open(path).read())
    out = []
    for line, body in initial_blocks(t):
        for stmt in body.split(";"):
            s = stmt.strip()
            if re.match(r"(begin\s+)?\$readmem[hb]\s*\(", s):
                continue
            for rx, why in BAD:
                if rx.search(s):
                    out.append(f"{path}:{line}: {why}: {' '.join(s.split())[:90]}")
                    break
    return out


if __name__ == "__main__":
    files = sys.argv[1:]
    if not files:
        sys.exit("usage: lint_initial_blocks.py file.v ...")
    found = [f for p in files for f in lint(p)]
    for f in found:
        print("FAIL", f)
    print(f"lint_initial_blocks: {len(files)} files, {len(found)} findings -> {'FAIL' if found else 'PASS'}")
    sys.exit(1 if found else 0)

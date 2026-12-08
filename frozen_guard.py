#!/usr/bin/env python3
"""
frozen_guard.py - proves the project's frozen files were never modified.

    python frozen_guard.py init     # run once, when the artifacts are frozen
    python frozen_guard.py check    # run before and after every change to the project
    python frozen_guard.py init --force   # re-baseline (only if the artifacts are deliberately replaced)

'init' records the SHA-256 of every protected file in FROZEN_MANIFEST.json and
refuses to overwrite an existing manifest. 'check' exits 1 if any protected
file changed, vanished, or if a new file appeared inside a protected folder.

Protected = the trained model, the prepared datasets, the quantized weights,
the exported .mem weight files and the recorded reference results. These are
the files every reported number depends on. Retraining or regenerating them
would silently change the project's results.
"""

import glob
import hashlib
import json
import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
MANIFEST = os.path.join(ROOT, "FROZEN_MANIFEST.json")

PATTERNS = [
    "models/baseline_fp32.keras",
    "data/processed/*.npz",
    "weights/int8_quantized.npz",
    "weights/mem/*.mem",
    "weights/layer1_shifts.txt",
    "weights/layer_shapes.txt",
    "results/fp32_reference.txt",
    "results/int8_validation.txt",
]
# folders where a NEW file would also be suspicious
WATCHED_DIRS = ["models", "data/processed", "weights/mem"]


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def protected_files():
    out = set()
    for pat in PATTERNS:
        for p in glob.glob(os.path.join(ROOT, pat)):
            if os.path.isfile(p):
                out.add(os.path.relpath(p, ROOT).replace(os.sep, "/"))
    return sorted(out)


def init(force):
    if os.path.exists(MANIFEST) and not force:
        print("FROZEN_MANIFEST.json already exists - refusing to overwrite.")
        print("(If the frozen files were changed on purpose, re-baseline with: python frozen_guard.py init --force)")
        return 1
    files = protected_files()
    if not files:
        print("No protected files found. Run this from the project root after "
              "the model/data/weights exist.")
        return 1
    manifest = {f: sha256(os.path.join(ROOT, f)) for f in files}
    with open(MANIFEST, "w") as fh:
        json.dump(manifest, fh, indent=2, sort_keys=True)
    print(f"recorded {len(files)} protected files in FROZEN_MANIFEST.json")
    for f in files:
        print("  ", f)
    print("\nNow commit it:  git add FROZEN_MANIFEST.json && git commit -m 'frozen manifest'")
    return 0


def check():
    if not os.path.exists(MANIFEST):
        print("FAIL: FROZEN_MANIFEST.json not found. Create it with: python frozen_guard.py init")
        return 2
    manifest = json.load(open(MANIFEST))
    bad = []
    for f, digest in manifest.items():
        p = os.path.join(ROOT, f)
        if not os.path.exists(p):
            bad.append(f"MISSING   {f}")
        elif sha256(p) != digest:
            bad.append(f"MODIFIED  {f}")
    known = set(manifest)
    for d in WATCHED_DIRS:
        for p in glob.glob(os.path.join(ROOT, d, "*")):
            rel = os.path.relpath(p, ROOT).replace(os.sep, "/")
            if os.path.isfile(p) and rel not in known and not rel.endswith((".pyc", ".gitkeep")):
                bad.append(f"NEW FILE  {rel}  (inside a protected folder)")
    if bad:
        print("FROZEN FILES CHANGED - STOP and tell the user:")
        for b in bad:
            print("  ", b)
        return 1
    print(f"OK: all {len(manifest)} frozen files unchanged")
    return 0


if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] not in ("init", "check"):
        print(__doc__)
        sys.exit(2)
    sys.exit(init("--force" in sys.argv) if sys.argv[1] == "init" else check())

"""
Draw the fixed, stratified DS2 test subset ONCE (HARDWARE_SPEC 3.1). Never re-draw.

Rule (fixed before any G2/G3 RTL result exists):
  - all F (388) and all Q (7) beats of DS2
  - fill to 2,000 with a seeded (seed 42) random draw of N, S, V, an equal number from each
  - order: round-robin over classes N,S,V,F,Q (each class list itself in seeded random order),
    so ANY prefix of the list contains every class as early as possible.
  - G2 uses rows 0..199, G6 uses rows 0..499, G3 uses rows 0..1999.

Run from the project root:
    .venv/bin/python scripts/make_subset.py
Refuses to overwrite an existing results/subset_indices.txt.
"""
import os
import sys
import numpy as np

OUT = "results/subset_indices.txt"
TOTAL, SEED = 2000, 42
C = ['N', 'S', 'V', 'F', 'Q']

if os.path.exists(OUT):
    print(f"{OUT} already exists - refusing to re-draw (HARDWARE_SPEC 3.1).")
    sys.exit(1)

y = np.load("data/processed/ds2.npz")['y']
rng = np.random.default_rng(SEED)
pools = {}
for c in (3, 4):                                   # F, Q: take all
    pools[c] = rng.permutation(np.where(y == c)[0])
rest = TOTAL - len(pools[3]) - len(pools[4])
base, extra = divmod(rest, 3)
for k, c in enumerate((0, 1, 2)):                  # N, S, V: equal seeded draws
    n = base + (1 if k < extra else 0)
    pools[c] = rng.choice(np.where(y == c)[0], size=n, replace=False)

order, ptr = [], {c: 0 for c in range(5)}
while len(order) < TOTAL:
    for c in range(5):
        if ptr[c] < len(pools[c]):
            order.append((int(pools[c][ptr[c]]), c))
            ptr[c] += 1

os.makedirs("results", exist_ok=True)
with open(OUT, "w") as f:
    f.write(f"# DS2 stratified subset, seed {SEED}, made by scripts/make_subset.py\n")
    f.write("# row ds2_index true_class   (G2 = rows 0-199, G6 = rows 0-499, G3 = rows 0-1999)\n")
    for r, (i, c) in enumerate(order):
        f.write(f"{r} {i} {C[c]}\n")
for n in (200, 500, 2000):
    cnt = np.bincount([c for _, c in order[:n]], minlength=5)
    print(f"first {n:4d}: " + "  ".join(f"{C[k]}={cnt[k]}" for k in range(5)))
print(f"wrote {OUT}")

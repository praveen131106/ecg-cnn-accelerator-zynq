"""Accuracy and per-class counts of the RTL predictions on the 2,000-row G3 subset.
Reads results/g3_win/rtl_out_*.txt (row, class, 5 logits, cycles) and the true labels in
results/subset_indices.txt. Checks class == argmax(logits) (lowest index on ties).
This is accuracy on a CLASS-BALANCED subset, not model accuracy.
    python scripts/g3_subset_stats.py > results/g3_win/g3_subset_stats.txt
"""
import glob

CL = "NSVFQ"
lab = {}
for ln in open("results/subset_indices.txt"):
    if ln.startswith("#") or not ln.strip():
        continue
    r, _, c = ln.split()
    lab[int(r)] = CL.index(c)

pred, bad_arg = {}, 0
for f in sorted(glob.glob("results/g3_win/rtl_out_*.txt")):
    for ln in open(f):
        v = [int(x) for x in ln.split()]
        r, c, lg = v[0], v[1], v[2:7]
        if c != lg.index(max(lg)):
            bad_arg += 1
        pred[r] = c

rows = sorted(pred)
assert rows == list(range(2000)), f"expected rows 0-1999, got {len(rows)}"
cm = [[0] * 5 for _ in range(5)]
for r in rows:
    cm[lab[r]][pred[r]] += 1
corr = sum(cm[i][i] for i in range(5))
print("G3 subset (rows 0-1999, seed-42 class-balanced subset of DS2), RTL predictions")
print("NOTE: class-balanced subset accuracy, NOT model accuracy (model accuracy: golden 90.18% on DS2)")
print(f"rows {len(rows)}, class != argmax(logits): {bad_arg}")
print(f"correct vs label: {corr}/{len(rows)} = {100 * corr / len(rows):.2f}%")
print("confusion (rows = true, cols = predicted)  N     S     V     F     Q   | total  Se%")
for i in range(5):
    t = sum(cm[i])
    se = 100 * cm[i][i] / t if t else 0
    print(f"  true {CL[i]}                              " + " ".join(f"{x:5d}" for x in cm[i])
          + f" | {t:5d}  {se:5.1f}")
print("predicted totals                         " + " ".join(f"{sum(cm[i][j] for i in range(5)):5d}" for j in range(5)))

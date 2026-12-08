"""
G1 cause analysis (diagnostic, not part of the model).

Part A (DS1 only): a float copy of the quantize_int8.py INT8 model (dequantized INT8 weights,
float biases, neutralised BN = divide by sqrt(1.001)), with the golden model's activation
treatment injected after every ReLU layer at the golden output scales:
    none      : float activations (this IS the quantize_int8 model)
    floor     : min(floor(a*2^s), 127) / 2^s      (what the integer golden model does)
    round     : min(floor(a*2^s + 0.5), 127) / 2^s (unbiased quantization noise only)
    bias_only : max(a - 0.5/2^s, 0)                (the -0.5 LSB offset only, no quantization)
If 'floor' reproduces the golden model and 'bias_only' reproduces the gap while 'round'
does not, the systematic floor offset is the cause.

Part B (DS2, analysis only, no choices made from it): the beats where golden and
quantize_int8 disagree - true class, transitions, records, and how borderline they were
(float logit margin top1 - top2).

Run from the project root:
    .venv/bin/python scripts/diag/g1_cause_analysis.py
"""
import os
import sys
import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

sys.path.insert(0, "python")
import golden_model as g  # noqa: E402

OUT = "results/golden/g1_cause_analysis.txt"
lines = []


def say(s=""):
    print(s)
    lines.append(s)


P, q = g.load_params()
sc = P['scales']
BN = 1.0 / np.sqrt(1.0 + 0.001)                     # neutralised BN in q_model (eps = 0.001)
Wf = {n: q[n + '_w'].astype(np.float64) / 2.0 ** int(q[n + '_shift'])
      for n in g.RELU_LAYERS + ['dense_2']}
Bf = {n: q[n + '_bias'].astype(np.float64) for n in g.RELU_LAYERS + ['dense_2']}
OUT_SCALE = {n: sc[n + '_out'] for n in g.RELU_LAYERS}


def act(a, n, mode):
    s = 2.0 ** OUT_SCALE[n]
    if mode == 'none':
        return a
    if mode == 'floor':
        return np.minimum(np.floor(a * s), 127) / s
    if mode == 'round':
        return np.minimum(np.floor(a * s + 0.5), 127) / s
    if mode == 'bias_only':
        return np.maximum(a - 0.5 / s, 0)
    raise ValueError(mode)


def float_forward(x_int, r_int, mode):
    a = (x_int / 2.0 ** int(q['x_shift']))[:, :, None]
    for n in g.CONV_LAYERS:
        K = Wf[n].shape[0]
        win = sliding_window_view(a, K, axis=1)
        z = (np.einsum('nlck,kco->nlo', win, Wf[n], optimize=True) + Bf[n]) * BN
        a = act(np.maximum(z, 0), n, mode)
        a = np.maximum(a[:, 0::2, :], a[:, 1::2, :])
    d = act(np.maximum(a.reshape(len(a), -1) @ Wf['dense'] + Bf['dense'], 0), 'dense', mode)
    rq = r_int / 2.0 ** np.array([int(v) for v in q['r_shift']])
    r = act(np.maximum(rq @ Wf['dense_1'] + Bf['dense_1'], 0), 'dense_1', mode)
    return np.concatenate([d, r], axis=1) @ Wf['dense_2'] + Bf['dense_2']   # pre-softmax logits


def batched(x_int, r_int, mode):
    return np.concatenate([float_forward(x_int[i:i + 1000], r_int[i:i + 1000], mode)
                           for i in range(0, len(x_int), 1000)])


# ---------------- sanity: numpy float copy == TF quantize_int8 model (DS2 cache) ----------------
d2 = np.load("data/processed/ds2.npz")
x2, r2 = g.quantize_inputs(d2['X'], d2['R'], q)
qpred2 = np.load("results/golden/qmodel_pred_ds2.npy")
gpred2 = np.load("results/golden/golden_pred_ds2.npy")
flog2 = batched(x2, r2, 'none')
fpred2 = flog2.argmax(1)
say("=== Sanity check: numpy float copy vs TensorFlow quantize_int8 model (DS2) ===")
say(f"prediction agreement: {100 * (fpred2 == qpred2).mean():.3f}%  "
    f"({int((fpred2 != qpred2).sum())} beats differ)")

# ---------------- Part A: DS1 only ----------------
d1 = np.load("data/processed/ds1.npz")
x1, r1 = g.quantize_inputs(d1['X'], d1['R'], q)
y1 = d1['y']
_, gpred1 = g.forward_batched(x1, r1, P)
base1 = batched(x1, r1, 'none').argmax(1)
say("\n=== Part A: float simulation of the activation treatment, full DS1 "
    f"({len(y1)} beats) ===")
say(f"{'variant':>10} {'acc DS1 %':>10} {'agree vs float-act %':>21} {'agree vs integer golden %':>26}")
say(f"{'golden':>10} {100 * (gpred1 == y1).mean():>10.2f} {100 * (gpred1 == base1).mean():>21.2f} {100.0:>26.2f}")
for mode in ['none', 'floor', 'round', 'bias_only']:
    p = batched(x1, r1, mode).argmax(1)
    say(f"{mode:>10} {100 * (p == y1).mean():>10.2f} {100 * (p == base1).mean():>21.2f} "
        f"{100 * (p == gpred1).mean():>26.2f}")

# ---------------- Part B: DS2 disagreeing beats ----------------
C = g.CLASSES
y2 = d2['y']
diff = gpred2 != qpred2
say(f"\n=== Part B: DS2 beats where golden != quantize_int8: {int(diff.sum())} "
    f"of {len(y2)} ({100 * diff.mean():.2f}%) ===")
say("\nBy true class:  class  beats  differ  differ%-of-class  share-of-all-differing")
for i, c in enumerate(C):
    m = y2 == i
    say(f"                {c:>5} {int(m.sum()):6d} {int((diff & m).sum()):7d} "
        f"{100 * (diff & m).sum() / max(m.sum(), 1):17.2f} {100 * (diff & m).sum() / diff.sum():23.2f}")

say("\nTransitions (rows = quantize_int8 prediction, cols = golden prediction), differing beats only:")
T = np.zeros((5, 5), dtype=int)
np.add.at(T, (qpred2[diff], gpred2[diff]), 1)
say("        " + "".join(f"{c:>7}" for c in C))
for i, c in enumerate(C):
    say(f"  {c:>5} " + "".join(f"{v:7d}" for v in T[i]))
right_q = (qpred2 == y2) & diff
right_g = (gpred2 == y2) & diff
say(f"\nOf the differing beats: quantize_int8 right {int(right_q.sum())}, golden right {int(right_g.sum())}, "
    f"both wrong {int((diff & ~right_q & ~right_g).sum())}")

srt = np.sort(flog2, axis=1)
margin = srt[:, -1] - srt[:, -2]                       # float model's top1 - top2 logit
say("\nHow borderline (float quantize_int8 logit margin top1 - top2):")
say(f"  median margin, all beats       : {np.median(margin):.3f}")
say(f"  median margin, differing beats : {np.median(margin[diff]):.3f}")
for t in [0.1, 0.25, 0.5, 1.0]:
    say(f"  margin < {t:<4}: {100 * (margin[diff] < t).mean():5.1f}% of differing beats vs "
        f"{100 * (margin < t).mean():5.1f}% of all beats")
order = np.argsort(margin)
say("  share of differing beats inside the k% most borderline beats:")
for k in [1, 2.4, 5, 10]:
    top = order[:int(len(order) * k / 100)]
    say(f"    lowest-margin {k:>4}% of beats contain {100 * diff[top].sum() / diff.sum():5.1f}% of differing beats")
# rank-based AUC: does a small margin predict a flip?
ranks = np.empty(len(margin))
ranks[np.argsort(-margin)] = np.arange(1, len(margin) + 1)
n1, n0 = diff.sum(), (~diff).sum()
auc = (ranks[diff].sum() - n1 * (n1 + 1) / 2) / (n1 * n0)
say(f"  AUC (small margin -> flip): {auc:.3f}   (0.5 = no relation, 1.0 = perfect)")

say("\nBy record (records with the most differing beats):")
rec = d2['rec']
rows = []
for rr_ in np.unique(rec):
    m = rec == rr_
    rows.append((int((diff & m).sum()), int(rr_), int(m.sum())))
rows.sort(reverse=True)
say("  record  beats  differ  differ%   share-of-all-differing")
for k, r_, n in rows[:8]:
    say(f"  {r_:6d} {n:6d} {k:7d} {100 * k / n:8.2f} {100 * k / diff.sum():12.2f}")

with open(OUT, "w") as f:
    f.write("command: .venv/bin/python scripts/diag/g1_cause_analysis.py\n\n" + "\n".join(lines) + "\n")
print(f"\nsaved {OUT}")

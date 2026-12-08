"""
Independent check that python/golden_model.py implements HARDWARE_SPEC section 2.

A second, deliberately simple implementation: plain Python ints and for-loops, written
straight from the spec rules (no numpy maths), compared value-for-value with the fast
numpy golden model on every layer output and on the final logits/class.

Run from the project root:
    .venv/bin/python scripts/diag/check_golden_scalar.py [n_beats]   (default 10, subset rows 0..n-1)
"""
import sys
import numpy as np

sys.path.insert(0, "python")
import golden_model as g  # noqa: E402

N = int(sys.argv[1]) if len(sys.argv) > 1 else 10
P, q = g.load_params()
sh, sc = P['shifts'], P['scales']
W = {k: v.tolist() for k, v in P['w'].items()}
B = {k: [int(x) for x in v] for k, v in P['bias'].items()}


def rq(acc, r):                      # spec 2.5: ReLU -> floor shift -> saturate 127
    acc = acc if acc > 0 else 0
    v = acc >> r                     # Python >> on ints is arithmetic floor
    return 127 if v > 127 else v


def conv(a, w, b, r):                # a[t][c], w[k][ci][co]
    K, CI, CO = len(w), len(w[0]), len(w[0][0])
    out = []
    for t in range(len(a) - K + 1):
        row = []
        for co in range(CO):
            acc = 0
            for k in range(K):
                for ci in range(CI):
                    acc += a[t + k][ci] * w[k][ci][co]
            row.append(rq(acc + b[co], r))
        out.append(row)
    return out


def pool(a):                         # spec 2.6: max of pairs, odd last sample dropped
    return [[max(a[2 * t][c], a[2 * t + 1][c]) for c in range(len(a[0]))] for t in range(len(a) // 2)]


def dense(x, scales, w, b, r=None):  # mixed scales: product << (s_max - s_i)
    smax = max(scales)
    out = []
    for o in range(len(w[0])):
        acc = 0
        for i in range(len(x)):
            acc += (x[i] * w[i][o]) << (smax - scales[i])
        acc += b[o]
        out.append(acc if r is None else rq(acc, r))
    return out


def scalar_net(x, rr):
    a = [[v] for v in x]
    lay = {}
    for n in g.CONV_LAYERS:
        y = conv(a, W[n], B[n], sh[n])
        a = pool(y)
        lay[n + '_relu'], lay[n + '_pool'] = y, a
    flat = [a[t][c] for t in range(len(a)) for c in range(len(a[0]))]   # t*32 + c
    d = dense(flat, sc['dense_in'] * len(flat), W['dense'], B['dense'], sh['dense'])
    r = dense(rr, sc['dense_1_in'], W['dense_1'], B['dense_1'], sh['dense_1'])
    cat = d + r
    logits = dense(cat, sc['dense_2_in'], W['dense_2'], B['dense_2'])
    best = 0
    for k in range(1, 5):            # spec 2.7: ties -> lowest index (strictly greater only)
        if logits[k] > logits[best]:
            best = k
    lay.update(flatten=flat, dense=d, dense_1=r, concat=cat, logits=logits, pred=best)
    return lay


rows = [l.split() for l in open("results/subset_indices.txt") if not l.startswith("#")]
idx = np.array([int(r[1]) for r in rows[:N]])
d2 = np.load("data/processed/ds2.npz")
x_int, r_int = g.quantize_inputs(d2['X'][idx], d2['R'][idx], q)
_, _, L = g.forward(x_int, r_int, P, keep=True)
keys = ['conv1d_relu', 'conv1d_pool', 'conv1d_1_relu', 'conv1d_1_pool', 'conv1d_2_relu',
        'conv1d_2_pool', 'flatten', 'dense', 'dense_1', 'concat', 'logits']
bad, tot = 0, 0
for j in range(N):
    S = scalar_net([int(v) for v in x_int[j]], [int(v) for v in r_int[j]])
    for k in keys:
        a, b = np.array(S[k]), np.asarray(L[k][j])
        bad += int((a != b).sum())
        tot += a.size
    bad += int(S['pred'] != L['pred'][j])
    tot += 1
    print(f"beat {idx[j]:6d}: pred scalar={S['pred']} numpy={int(L['pred'][j])}  logits={S['logits']}")
print(f"SCALAR CHECK: {'PASS' if bad == 0 else 'FAIL'} - {bad} mismatches in {tot} values over {N} beats")
sys.exit(0 if bad == 0 else 1)

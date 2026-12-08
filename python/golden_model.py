"""
golden_model.py - integer-only reference model of the WHOLE network (gate G1).

This is the judge for every RTL test. It uses only integers (numpy int64) once the
inputs are quantized, and follows HARDWARE_SPEC section 2 exactly:

    acc   = sum(x_int8 * w_int8)          (signed, fits easily in 32 bits)
    acc  += bias_int32                    (bias stored at the accumulator scale)
    acc   = max(acc, 0)                   (ReLU)
    q     = acc >> r                      (arithmetic floor shift, NOT rounding)
    q     = min(q, 127)                   (saturate)
    then max-pool (conv layers only), on the INT8 values.
    Final layer: raw acc + bias (no ReLU / shift / saturate), argmax, ties -> lowest index.

Scale bookkeeping ("scale s" means: real value = int / 2^s):
    accumulator scale = input scale + weight scale
    output scale      = accumulator scale - r

Mixed-scale inputs (RR features [4,4,4,5], and the concat [dense, dense_1]):
    each product x_i*w_ij is shifted LEFT by (s_max - s_i) before it is added, so the
    accumulator sits at scale (s_max + weight scale). This is exact (no bits lost) and
    costs one tiny constant shift per input in hardware.

Shift amounts r for every ReLU layer are calibrated on DS1 ONLY, with the same rule and
the same 8,000-beat sample (seed 0) as python/calibrate_layer1.py: r = the smallest
shift that makes the largest post-ReLU value seen fit in 127. Layer 1 must come out as
r = 6, which is asserted.

Nothing in models/, data/, weights/ is written. Outputs go to results/golden/.

Run from the project root:
    .venv/bin/python python/golden_model.py calibrate   # DS1 -> results/golden/golden_params.json + bias .mem files
    .venv/bin/python python/golden_model.py check_l1    # layer 1 vs the existing verified reference
    .venv/bin/python python/golden_model.py eval        # full DS2: accuracy, sens/PPV, agreement with quantize_int8
"""

import json
import os
import sys

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

WEIGHTS_IN = "weights/int8_quantized.npz"
DATA_DIR = "data/processed"
OUT_DIR = "results/golden"
PARAMS_JSON = os.path.join(OUT_DIR, "golden_params.json")

CLASSES = ['N', 'S', 'V', 'F', 'Q']
RR_MIN, RR_MAX = 0.25, 2.00          # same constants as quantize_int8.py
CALIB_SAMPLE = 8000                  # same as calibrate_layer1.py
CALIB_SEED = 0                       # same as calibrate_layer1.py
BATCH = 1000                         # beats per chunk (keeps RAM low)

CONV_LAYERS = ['conv1d', 'conv1d_1', 'conv1d_2']
RELU_LAYERS = CONV_LAYERS + ['dense', 'dense_1']


# --------------------------------------------------------------------------
# input quantization (identical formulas to quantize_int8.py)
# --------------------------------------------------------------------------
def quantize(x, shift):
    q = np.round(np.asarray(x, dtype=np.float32) * (2.0 ** shift))
    return np.clip(q, -128, 127).astype(np.int64)


def quantize_inputs(X, R, q):
    """X: (N,180) float beats, R: (N,4) raw RR seconds -> int8-valued int64 arrays."""
    rr = np.load(f"{DATA_DIR}/rr_norm.npz")
    Rn = (np.clip(R, RR_MIN, RR_MAX) - rr['mean']) / rr['std']
    x_int = quantize(X, int(q['x_shift']))
    r_shift = [int(s) for s in q['r_shift']]
    r_int = np.stack([quantize(Rn[:, i], r_shift[i]) for i in range(4)], axis=1)
    return x_int, r_int


# --------------------------------------------------------------------------
# integer layer primitives
# --------------------------------------------------------------------------
def requant(acc, r):
    """ReLU -> floor right shift by r -> saturate to 127."""
    return np.minimum(np.maximum(acc, 0) >> r, 127)


def conv_acc(a, w, b):
    """a: (N, L, Cin) int, w: (K, Cin, Cout) int8, b: (Cout,) int -> (N, L-K+1, Cout)."""
    K = w.shape[0]
    win = sliding_window_view(a, K, axis=1)          # (N, Lout, Cin, K)
    return np.einsum('nlck,kco->nlo', win, w.astype(np.int64), optimize=True) + b


def maxpool2(a):
    """Keras MaxPooling1D(2, 2, 'valid'): an odd last sample would be dropped."""
    L = (a.shape[1] // 2) * 2
    return np.maximum(a[:, 0:L:2, :], a[:, 1:L:2, :])


def mixed_dense_acc(a, in_scales, w, b):
    """Dense with per-input scales: product_i <<= (s_max - s_i)."""
    s_max = max(in_scales)
    lsh = np.array([s_max - s for s in in_scales], dtype=np.int64)
    prod = a[:, :, None] * w.astype(np.int64)[None, :, :]      # (N, in, out)
    return (prod << lsh[None, :, None]).sum(axis=1) + b


# --------------------------------------------------------------------------
# parameters
# --------------------------------------------------------------------------
def scale_chain(q, shifts):
    """Given the requant shifts r per ReLU layer, return every scale + acc scale."""
    s = {}
    x_s = int(q['x_shift'])
    a = x_s
    for n in CONV_LAYERS:
        s[n + '_in'] = [a]
        s[n + '_acc'] = a + int(q[n + '_shift'])
        a = s[n + '_acc'] - shifts.get(n, 0)
        s[n + '_out'] = a
    s['dense_in'] = [a]
    s['dense_acc'] = a + int(q['dense_shift'])
    s['dense_out'] = s['dense_acc'] - shifts.get('dense', 0)
    rs = [int(v) for v in q['r_shift']]
    s['dense_1_in'] = rs
    s['dense_1_acc'] = max(rs) + int(q['dense_1_shift'])
    s['dense_1_out'] = s['dense_1_acc'] - shifts.get('dense_1', 0)
    s['dense_2_in'] = [s['dense_out']] * 32 + [s['dense_1_out']] * 16
    s['dense_2_acc'] = max(s['dense_2_in']) + int(q['dense_2_shift'])
    return s


def int_biases(q, scales):
    return {n: np.round(q[n + '_bias'].astype(np.float64) * 2.0 ** scales[n + '_acc']).astype(np.int64)
            for n in RELU_LAYERS + ['dense_2']}


def load_params():
    with open(PARAMS_JSON) as f:
        p = json.load(f)
    q = np.load(WEIGHTS_IN)
    P = dict(shifts=p['shifts'], scales=p['scales'],
             bias={k: np.array(v, dtype=np.int64) for k, v in p['bias_int'].items()},
             w={n: q[n + '_w'].astype(np.int64) for n in RELU_LAYERS + ['dense_2']})
    return P, q


# --------------------------------------------------------------------------
# the forward pass
# --------------------------------------------------------------------------
def forward(x_int, r_int, P, upto=None, keep=False):
    """Integer forward pass. Returns (logits, pred, layers-dict if keep).

    upto: stop after this ReLU layer (used during calibration, returns the
    post-ReLU accumulator of that layer before the shift)."""
    sh, sc, b, w = P['shifts'], P['scales'], P['bias'], P['w']
    L = {}
    a = x_int[:, :, None]                                  # (N, 180, 1)
    for n in CONV_LAYERS:
        acc = conv_acc(a, w[n], b[n])
        if upto == n:
            return np.maximum(acc, 0)
        y = requant(acc, sh[n])
        a = maxpool2(y)
        if keep:
            L[n + '_acc'] = acc          # acc + bias, before ReLU
            L[n + '_relu'] = y           # after requant, before pool
            L[n + '_pool'] = a
    flat = a.reshape(a.shape[0], -1)                      # index = t*32 + c (channel fastest)
    acc = flat @ w['dense'] + b['dense']
    if upto == 'dense':
        return np.maximum(acc, 0)
    d = requant(acc, sh['dense'])
    acc1 = mixed_dense_acc(r_int, sc['dense_1_in'], w['dense_1'], b['dense_1'])
    if upto == 'dense_1':
        return np.maximum(acc1, 0)
    r = requant(acc1, sh['dense_1'])
    cat = np.concatenate([d, r], axis=1)                  # [dense(32), dense_1(16)]
    logits = mixed_dense_acc(cat, sc['dense_2_in'], w['dense_2'], b['dense_2'])
    pred = np.argmax(logits, axis=1)                      # numpy argmax: first max = lowest index
    if keep:
        L.update(flatten=flat, dense_acc=acc, dense=d, dense_1_acc=acc1, dense_1=r,
                 concat=cat, logits=logits, pred=pred)
    assert np.abs(logits).max() < 2 ** 31
    return logits, pred, (L if keep else None)


def forward_batched(x_int, r_int, P):
    logits, preds = [], []
    for i in range(0, len(x_int), BATCH):
        lg, pr, _ = forward(x_int[i:i + BATCH], r_int[i:i + BATCH], P)
        logits.append(lg)
        preds.append(pr)
    return np.concatenate(logits), np.concatenate(preds)


# --------------------------------------------------------------------------
# commands
# --------------------------------------------------------------------------
def to_hex(v, bits):
    return format(int(v) & ((1 << bits) - 1), f"0{bits // 4}x")


def cmd_calibrate():
    q = np.load(WEIGHTS_IN)
    d1 = np.load(f"{DATA_DIR}/ds1.npz")
    rng = np.random.default_rng(CALIB_SEED)
    idx = rng.choice(len(d1['X']), size=min(CALIB_SAMPLE, len(d1['X'])), replace=False)
    x_int, r_int = quantize_inputs(d1['X'][idx], d1['R'][idx], q)

    shifts, log = {}, []
    for n in RELU_LAYERS:
        scales = scale_chain(q, shifts)
        P = dict(shifts=shifts, scales=scales, bias=int_biases(q, scales),
                 w={k: q[k + '_w'].astype(np.int64) for k in RELU_LAYERS + ['dense_2']})
        mx = max(int(forward(x_int[i:i + BATCH], r_int[i:i + BATCH], P, upto=n).max())
                 for i in range(0, len(x_int), BATCH))
        r, v = 0, mx
        while v > 127:                     # exactly the loop in calibrate_layer1.py
            v >>= 1
            r += 1
        shifts[n] = r
        line = (f"{n:9s} in_scale={scales[n + '_in'] if n != 'dense_1' else scales['dense_1_in']} "
                f"acc_scale={scales[n + '_acc']:2d}  max_post_relu(DS1)={mx:7d}  r={r}  "
                f"out_scale={scales[n + '_acc'] - r}")
        log.append(line)
        print(line)

    assert shifts['conv1d'] == 6, "layer-1 shift must reproduce weights/layer1_shifts.txt (6)"
    scales = scale_chain(q, shifts)
    bias = int_biases(q, scales)
    print(f"dense_2   acc_scale={scales['dense_2_acc']}  (raw logits, argmax)")
    for n, v in bias.items():
        print(f"bias {n:8s} range [{v.min()}, {v.max()}]")
        assert np.abs(v).max() < 2 ** 31

    # layer-1 bias must equal the frozen conv1d_bias.mem
    from layer1_golden_ref import read_mem_signed
    assert np.array_equal(bias['conv1d'], read_mem_signed("weights/mem/conv1d_bias.mem", 16))

    os.makedirs(os.path.join(OUT_DIR, "mem"), exist_ok=True)
    for n, v in bias.items():
        with open(os.path.join(OUT_DIR, "mem", f"{n}_bias32.mem"), "w") as f:
            f.writelines(to_hex(x, 32) + "\n" for x in v)
    with open(PARAMS_JSON, "w") as f:
        json.dump(dict(note="generated by python/golden_model.py calibrate (DS1 only, seed 0, 8000 beats)",
                       shifts=shifts, scales=scales,
                       bias_int={k: v.tolist() for k, v in bias.items()},
                       calibration_log=log), f, indent=1)
    print(f"\nwrote {PARAMS_JSON} and {OUT_DIR}/mem/*_bias32.mem")


def cmd_check_l1():
    """Layer-1 output of this model == the existing verified reference (layer1_golden_ref.py)."""
    import layer1_golden_ref as ref
    P, q = load_params()
    w1 = P['w']['conv1d']
    b16 = np.array(ref.read_mem_signed(ref.BIAS_MEM, 16), dtype=np.int16)
    w8 = np.array(ref.read_mem_signed(ref.WEIGHTS_MEM, 8), dtype=np.int8).reshape(5, 16)
    n_bad, n_tot = 0, 0

    # (a) the 7 stored test-vector bundles in tb/vectors/layer1/
    vdir = "tb/vectors/layer1"
    names = sorted(f[:-7] for f in os.listdir(vdir) if f.endswith("_in.mem"))
    for nm in names:
        x = np.array(ref.read_mem_signed(f"{vdir}/{nm}_in.mem", 8), dtype=np.int64)
        exp = np.array(ref.read_mem_signed(f"{vdir}/{nm}_out.mem", 8), dtype=np.int64).reshape(176, 16)
        got = requant(conv_acc(x[None, :, None], w1, P['bias']['conv1d']), P['shifts']['conv1d'])[0]
        bad = int((got != exp).sum())
        n_bad += bad
        n_tot += exp.size
        print(f"  {nm:26s} mismatches {bad}/{exp.size}")

    # (b) 300 DS2 beats against the reference function itself
    d2 = np.load(f"{DATA_DIR}/ds2.npz")
    rng = np.random.default_rng(123)
    idx = rng.choice(len(d2['X']), 300, replace=False)
    x_int, _ = quantize_inputs(d2['X'][idx], d2['R'][idx], q)
    got = requant(conv_acc(x_int[:, :, None], w1, P['bias']['conv1d']), P['shifts']['conv1d'])
    for j in range(len(idx)):
        exp = ref.conv1d_layer1_hw(x_int[j].astype(np.int8), w8, b16, right_shift=6).astype(np.int64)
        n_bad += int((got[j] != exp).sum())
        n_tot += exp.size
    print(f"  300 DS2 beats vs conv1d_layer1_hw(): checked")
    print(f"LAYER-1 CHECK: {'PASS' if n_bad == 0 else 'FAIL'} - {n_bad} mismatches in {n_tot} values")
    return 0 if n_bad == 0 else 1


def qmodel_preds_ds2():
    """quantize_int8.py's INT8 predictions on DS2 (recomputed with its own functions, cached)."""
    cache = os.path.join(OUT_DIR, "qmodel_pred_ds2.npy")
    if os.path.exists(cache):
        return np.load(cache)
    os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "3")
    import quantize_int8 as qi
    from tensorflow import keras
    model = keras.models.load_model(qi.MODEL_PATH)
    layer = {l.name: l for l in model.layers}
    qm = keras.models.clone_model(model)
    qm.set_weights(model.get_weights())
    for cname, bname in zip(qi.CONV_NAMES, qi.BN_NAMES):
        w, b = layer[cname].get_weights()
        w_f, b_f = qi.fold_bn(w, b, layer[bname])
        _, _, w_deq = qi.quantize_layer(w_f, cname, [])
        qm.get_layer(cname).set_weights([w_deq, b_f])
        shp = layer[bname].get_weights()[0].shape
        qm.get_layer(bname).set_weights([np.ones(shp, np.float32), np.zeros(shp, np.float32),
                                         np.zeros(shp, np.float32), np.ones(shp, np.float32)])
    for dname in qi.DENSE_NAMES:
        w, b = layer[dname].get_weights()
        _, _, w_deq = qi.quantize_layer(w, dname, [])
        qm.get_layer(dname).set_weights([w_deq, b])
    d2 = np.load(f"{DATA_DIR}/ds2.npz")
    rr = np.load(f"{DATA_DIR}/rr_norm.npz")
    X2, R2 = d2['X'], d2['R']
    Rn = (np.clip(R2, RR_MIN, RR_MAX) - rr['mean']) / rr['std']
    x_s = qi.find_shift(np.abs(X2).max())
    r_s = [qi.find_shift(np.abs(Rn[:, i]).max()) for i in range(4)]
    Xq = qi.dequantize(qi.quantize(X2, x_s), x_s)
    Rq = np.stack([qi.dequantize(qi.quantize(Rn[:, i], r_s[i]), r_s[i]) for i in range(4)], axis=1)
    pred = qm.predict([Xq[..., None], Rq], verbose=0, batch_size=512).argmax(axis=1)
    os.makedirs(OUT_DIR, exist_ok=True)
    np.save(cache, pred)
    return pred


def report(y, pred, title):
    cm = np.zeros((5, 5), dtype=np.int64)
    np.add.at(cm, (y, pred), 1)
    lines = [title, f"Overall accuracy: {100 * np.trace(cm) / cm.sum():.2f}%  ({np.trace(cm)}/{cm.sum()})",
             f"{'Class':>6}{'Support':>10}{'Sens %':>10}{'PPV %':>10}"]
    for i, c in enumerate(CLASSES):
        tp, sup, pr = cm[i, i], cm[i].sum(), cm[:, i].sum()
        lines.append(f"{c:>6}{sup:>10}{100 * tp / sup if sup else float('nan'):>10.2f}"
                     f"{100 * tp / pr if pr else float('nan'):>10.2f}")
    lines.append("confusion matrix (rows = true N,S,V,F,Q; cols = predicted):")
    lines += ["  " + " ".join(f"{v:6d}" for v in row) for row in cm]
    return "\n".join(lines), 100 * np.trace(cm) / cm.sum()


def cmd_eval():
    P, q = load_params()
    d2 = np.load(f"{DATA_DIR}/ds2.npz")
    x_int, r_int = quantize_inputs(d2['X'], d2['R'], q)
    logits, pred = forward_batched(x_int, r_int, P)
    np.save(os.path.join(OUT_DIR, "golden_pred_ds2.npy"), pred)
    qpred = qmodel_preds_ds2()
    text, acc = report(d2['y'], pred, "=== Integer golden model on full DS2 ===")
    qtext, qacc = report(d2['y'], qpred, "=== quantize_int8.py INT8 model (float activations), recomputed ===")
    agree = 100 * float((pred == qpred).mean())
    ties = int((np.sort(logits, axis=1)[:, -1] == np.sort(logits, axis=1)[:, -2]).sum())
    out = "\n".join([
        text, "", qtext, "",
        f"golden vs quantize_int8 prediction agreement: {agree:.2f}%",
        f"beats with a tie for the top logit: {ties}",
        f"logit range: [{logits.min()}, {logits.max()}]",
        f"G1 rule: |acc - 89.09| <= 0.30 -> {abs(acc - 89.09):.2f} pp -> {'OK' if abs(acc - 89.09) <= 0.30 else 'FAIL'}",
        f"G1 rule: agreement >= 99%     -> {agree:.2f}%  -> {'OK' if agree >= 99.0 else 'FAIL'}",
    ])
    print(out)
    with open(os.path.join(OUT_DIR, "g1_eval.txt"), "w") as f:
        f.write("command: .venv/bin/python python/golden_model.py eval\n\n" + out + "\n")
    return 0 if (abs(acc - 89.09) <= 0.30 and agree >= 99.0) else 1


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    cmds = dict(calibrate=cmd_calibrate, check_l1=cmd_check_l1, eval=cmd_eval)
    if len(sys.argv) < 2 or sys.argv[1] not in cmds:
        print(__doc__)
        sys.exit(2)
    sys.exit(cmds[sys.argv[1]]() or 0)

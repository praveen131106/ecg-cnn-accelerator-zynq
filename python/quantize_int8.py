"""
INT8 quantization and validation.

Folds BatchNorm into the preceding convolution (BN adds no hardware cost
once folded in), then quantizes every weight tensor to INT8 using a
per-layer power-of-two scale, so every rescale in hardware is a bit
shift, never a multiply or divide.

Checks the accuracy COST of INT8 weight precision alone, using
quantized-then-dequantized weights in an ordinary float forward pass.
Exact integer hardware arithmetic is verified later, layer by layer,
alongside the RTL for each layer.

Run from the project root:
    python python/quantize_int8.py
"""

import os
import numpy as np
import tensorflow as tf
from tensorflow import keras

MODEL_PATH = "models/baseline_fp32.keras"
DATA_DIR = "data/processed"
WEIGHTS_DIR = "weights"
RESULT_OUT = "results/int8_validation.txt"

CLASSES = ['N', 'S', 'V', 'F', 'Q']
RR_MIN, RR_MAX = 0.25, 2.00

CONV_NAMES = ['conv1d', 'conv1d_1', 'conv1d_2']
BN_NAMES = ['batch_normalization', 'batch_normalization_1', 'batch_normalization_2']
DENSE_NAMES = ['dense', 'dense_1', 'dense_2']   # conv-head(32), rr-branch(16), classifier(5)


def find_shift(max_abs, target=127.0):
    """Largest integer shift s such that round(max_abs * 2^s) <= target.
    A power-of-two scale means hardware rescales with a bit shift."""
    if max_abs < 1e-9:
        return 0
    s = 0
    while max_abs * (2.0 ** (s + 1)) <= target:
        s += 1
    return s


def quantize(x, shift):
    q = np.round(x * (2.0 ** shift))
    return np.clip(q, -128, 127).astype(np.int8)


def dequantize(q, shift):
    return q.astype(np.float32) / (2.0 ** shift)


def fold_bn(conv_w, conv_b, bn_layer):
    """Fold BatchNorm into the conv weights/bias. The target hardware
    never implements BN separately."""
    gamma, beta, mean, var = bn_layer.get_weights()
    eps = bn_layer.epsilon
    scale = gamma / np.sqrt(var + eps)
    w_folded = conv_w * scale[np.newaxis, np.newaxis, :]
    b_folded = conv_b * scale + beta - mean * scale
    return w_folded.astype(np.float32), b_folded.astype(np.float32)


def quantize_layer(w, name, log):
    w_shift = find_shift(np.abs(w).max())
    w_q = quantize(w, w_shift)
    log.append(f"  {name}: shift={w_shift}  "
              f"float range=[{w.min():.4f}, {w.max():.4f}]  "
              f"int8 range=[{int(w_q.min())}, {int(w_q.max())}]")
    return w_q, w_shift, dequantize(w_q, w_shift)


def cm_report(y_true, y_pred, title, fh):
    n = len(CLASSES)
    cm = np.zeros((n, n), dtype=np.int64)
    for t, p in zip(y_true, y_pred):
        cm[t, p] += 1
    acc = np.trace(cm) / cm.sum()
    lines = [f"\n{title}", f"Overall accuracy: {100 * acc:.2f}%"]
    lines.append(f"{'Class':>6}{'Support':>10}{'Sens %':>10}{'PPV %':>10}")
    for i, c in enumerate(CLASSES):
        tp, sup, pred = cm[i, i], cm[i].sum(), cm[:, i].sum()
        sens = 100 * tp / sup if sup else float('nan')
        ppv = 100 * tp / pred if pred else float('nan')
        lines.append(f"{c:>6}{sup:>10}{sens:>10.2f}{ppv:>10.2f}")
    text = "\n".join(lines)
    print(text)
    fh.write(text + "\n")


if __name__ == "__main__":
    model = keras.models.load_model(MODEL_PATH)
    print("Model layers:", [l.name for l in model.layers])
    layer = {l.name: l for l in model.layers}

    d2 = np.load(f"{DATA_DIR}/ds2.npz")
    X2, R2, y2 = d2['X'], d2['R'], d2['y']
    rr_norm = np.load(f"{DATA_DIR}/rr_norm.npz")
    rr_mean, rr_std = rr_norm['mean'], rr_norm['std']

    os.makedirs(WEIGHTS_DIR, exist_ok=True)
    os.makedirs("results", exist_ok=True)
    log = ["Per-layer INT8 quantization (power-of-two scales, BatchNorm folded in)\n"]

    q_weights = {}

    for cname, bname in zip(CONV_NAMES, BN_NAMES):
        w, b = layer[cname].get_weights()
        w_f, b_f = fold_bn(w, b, layer[bname])
        w_q, w_shift, w_deq = quantize_layer(w_f, cname, log)
        q_weights[cname] = dict(w_int=w_q, w_shift=w_shift, w_deq=w_deq, bias=b_f)

    for dname in DENSE_NAMES:
        w, b = layer[dname].get_weights()
        w_q, w_shift, w_deq = quantize_layer(w, dname, log)
        q_weights[dname] = dict(w_int=w_q, w_shift=w_shift, w_deq=w_deq, bias=b)

    print("\n".join(log))

    # Build a float model using the quantized-then-dequantized weights,
    # to measure accuracy lost to INT8 precision alone.
    q_model = keras.models.clone_model(model)
    q_model.set_weights(model.get_weights())

    for cname, bname in zip(CONV_NAMES, BN_NAMES):
        qd = q_weights[cname]
        q_model.get_layer(cname).set_weights([qd['w_deq'], qd['bias']])
        shape = layer[bname].get_weights()[0].shape
        # Neutralise BN: it is already folded into the conv above.
        q_model.get_layer(bname).set_weights([
            np.ones(shape, dtype=np.float32),    # gamma
            np.zeros(shape, dtype=np.float32),   # beta
            np.zeros(shape, dtype=np.float32),   # moving mean
            np.ones(shape, dtype=np.float32),    # moving variance
        ])

    for dname in DENSE_NAMES:
        qd = q_weights[dname]
        q_model.get_layer(dname).set_weights([qd['w_deq'], qd['bias']])

    # Quantize the two model inputs the same way.
    x_shift = find_shift(np.abs(X2).max())
    Rn = (np.clip(R2, RR_MIN, RR_MAX) - rr_mean) / rr_std
    r_shifts = [find_shift(np.abs(Rn[:, i]).max()) for i in range(4)]
    print(f"\ninput signal shift = {x_shift}")
    print(f"rr feature shifts  = {r_shifts}")

    Xq = dequantize(quantize(X2, x_shift), x_shift)
    Rq = np.stack([dequantize(quantize(Rn[:, i], r_shifts[i]), r_shifts[i])
                   for i in range(4)], axis=1)

    fp32_pred = model.predict([X2[..., np.newaxis], Rn], verbose=0).argmax(axis=1)
    int8_pred = q_model.predict([Xq[..., np.newaxis], Rq], verbose=0).argmax(axis=1)
    agree = float((fp32_pred == int8_pred).mean())
    print(f"\nFP32 vs INT8 prediction agreement: {100 * agree:.2f}%")

    with open(RESULT_OUT, "w") as fh:
        fh.write("\n".join(log) + "\n")
        fh.write(f"\ninput signal shift = {x_shift}\n")
        fh.write(f"rr feature shifts  = {r_shifts}\n")
        fh.write(f"\nFP32 vs INT8 prediction agreement: {100 * agree:.2f}%\n")
        cm_report(y2, fp32_pred,
                 "=== FP32 recomputed (should match results/fp32_reference.txt) ===", fh)
        cm_report(y2, int8_pred,
                 "=== INT8 (quantized weights + activations) ===", fh)

    np.savez(f"{WEIGHTS_DIR}/int8_quantized.npz",
             **{f"{k}_w": v['w_int'] for k, v in q_weights.items()},
             **{f"{k}_shift": v['w_shift'] for k, v in q_weights.items()},
             **{f"{k}_bias": v['bias'] for k, v in q_weights.items()},
             x_shift=x_shift, r_shift=np.array(r_shifts))

    print(f"\nquantized weights saved to {WEIGHTS_DIR}/int8_quantized.npz")
    print(f"validation report saved to {RESULT_OUT}")

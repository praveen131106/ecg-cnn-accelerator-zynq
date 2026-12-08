"""
Calibrate Layer 1's output shift and export its bias.

The input shift (4) and weight shift (5) are already fixed from
quantize_int8.py. Their combination sets the accumulator's scale:
2^(4+5) = 2^9. Bias must be added at that exact scale - not at the
weight's own scale - which is why it wasn't exported earlier.

The OUTPUT shift (how far to bring the accumulator back down to INT8
after bias and ReLU) cannot be chosen from the weights alone - it
depends on the actual range of values this layer produces, which is
only knowable by running it on real data. That's what this script does.

Run from the project root:
    python python/calibrate_layer1.py
"""

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

WEIGHTS_IN = "weights/int8_quantized.npz"
DATA_DIR = "data/processed"
MEM_DIR = "weights/mem"

X_SHIFT = 4          # input signal shift, from quantize_int8.py
SAMPLE_SIZE = 8000    # beats used for calibration - large enough to be
                      # representative, small enough for a low-end laptop


def to_hex16(v):
    """int16 value -> 4-hex-digit two's complement string."""
    return format(int(v) & 0xFFFF, '04x')


if __name__ == "__main__":
    q = np.load(WEIGHTS_IN)
    w_int = q["conv1d_w"]           # shape (5, 1, 16), int8
    w_shift = int(q["conv1d_shift"])
    bias_float = q["conv1d_bias"]   # shape (16,), BatchNorm already folded in

    d1 = np.load(f"{DATA_DIR}/ds1.npz")
    X1 = d1["X"]                     # (51010, 180) float32, z-scored beats

    acc_shift = X_SHIFT + w_shift
    print(f"input shift = {X_SHIFT}, weight shift = {w_shift}, "
         f"accumulator scale = 2^{acc_shift}")

    # Bias lives at the accumulator's scale, not the weight's.
    bias_int = np.round(bias_float * (2.0 ** acc_shift)).astype(np.int32)
    print(f"bias (int, scale 2^{acc_shift}): {bias_int}")
    print(f"bias magnitude range: [{bias_int.min()}, {bias_int.max()}]")

    # Run this layer's integer datapath on a representative sample of
    # real training beats to find the actual post-ReLU value range.
    rng = np.random.default_rng(0)
    n_sample = min(SAMPLE_SIZE, len(X1))   # never ask for more than exists
    idx = rng.choice(len(X1), size=n_sample, replace=False)
    sample = X1[idx]
    if n_sample < SAMPLE_SIZE:
        print(f"(dataset has only {len(X1)} beats - using all of them "
             f"instead of the requested {SAMPLE_SIZE})")

    x_int = np.round(sample * (2.0 ** X_SHIFT))
    x_int = np.clip(x_int, -128, 127).astype(np.int64)         # (N, 180)

    windows = sliding_window_view(x_int, window_shape=5, axis=1)  # (N, 176, 5)
    acc = np.einsum('ntk,kc->ntc', windows, w_int[:, 0, :])        # (N, 176, 16)
    acc = acc + bias_int                                            # broadcast bias
    post_relu = np.maximum(acc, 0)                                   # ReLU

    max_post_relu = int(post_relu.max())
    print(f"\nmax post-ReLU pre-activation value seen "
         f"(sample of {SAMPLE_SIZE} beats): {max_post_relu}  "
         f"(at scale 2^{acc_shift})")

    # Choose the output shift so this maximum fits INT8's positive range.
    extra_shift = 0
    val = max_post_relu
    while val > 127:
        val >>= 1
        extra_shift += 1
    output_shift = acc_shift - extra_shift

    print(f"chosen output shift = {output_shift}  "
         f"(right-shift by {extra_shift} bit(s) when requantizing)")
    print(f"\nNote: this is calibrated on a sample, not the full dataset. "
         f"Step 4 (golden-vector comparison on real DS2 beats) will catch "
         f"it directly if any beat saturates against this bound.")

    import os
    os.makedirs(MEM_DIR, exist_ok=True)
    with open(f"{MEM_DIR}/conv1d_bias.mem", "w") as f:
        for b in bias_int:
            f.write(to_hex16(b) + "\n")

    with open("weights/layer1_shifts.txt", "w") as f:
        f.write(f"input_shift={X_SHIFT}\n")
        f.write(f"weight_shift={w_shift}\n")
        f.write(f"accumulator_shift={acc_shift}\n")
        f.write(f"max_post_relu_sampled={max_post_relu}\n")
        f.write(f"right_shift_amount={extra_shift}\n")
        f.write(f"output_shift={output_shift}\n")

    print(f"\nbias exported to {MEM_DIR}/conv1d_bias.mem")
    print(f"shifts documented in weights/layer1_shifts.txt")

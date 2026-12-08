"""
Standalone hardware-accurate Python golden reference for Conv1D Layer 1.

Models the exact fixed-point integer arithmetic for `conv1d` (with folded
BatchNorm, bias addition, ReLU, bit-shift requantization, and INT8 saturation)
using ONLY the exported hardware artifacts in `weights/`:
  - weights/mem/conv1d_weights.mem  (80 INT8 weights, shape (5, 1, 16))
  - weights/mem/conv1d_bias.mem     (16 INT16 biases at scale 2^9)
  - weights/layer1_shifts.txt       (input_shift=4, right_shift_amount=6, output_shift=3)

Generates deterministic hex test vectors and golden outputs under
`tb/vectors/layer1/` without modifying any existing dataset, model, weights,
or results files.

Run from the project root:
    python python/layer1_golden_ref.py
"""

import json
import os
import numpy as np

WEIGHTS_MEM = "weights/mem/conv1d_weights.mem"
BIAS_MEM = "weights/mem/conv1d_bias.mem"
SHIFTS_TXT = "weights/layer1_shifts.txt"
DS2_NPZ = "data/processed/ds2.npz"
OUT_DIR = "tb/vectors/layer1"

IN_LEN = 180
KERNEL_SIZE = 5
OUT_LEN = IN_LEN - KERNEL_SIZE + 1  # 176 (valid padding, stride 1)
OUT_CH = 16


def load_shifts(path=SHIFTS_TXT):
    """Parse key=value integer shift parameters from weights/layer1_shifts.txt."""
    cfg = {}
    with open(path, "r") as f:
        for line in f:
            line = line.strip()
            if not line or "=" not in line:
                continue
            k, v = line.split("=", 1)
            cfg[k.strip()] = int(v.strip())
    return cfg


def read_mem_signed(path, bit_width):
    """Read two's-complement hex lines from a Verilog $readmemh file."""
    vals = []
    half = 1 << (bit_width - 1)
    mod = 1 << bit_width
    with open(path, "r") as f:
        for line in f:
            s = line.strip()
            if not s or s.startswith("//"):
                continue
            v = int(s, 16)
            if v >= half:
                v -= mod
            vals.append(v)
    return vals


def to_hex(val, bits=8):
    """Format signed integer as zero-padded lowercase two's-complement hex."""
    mask = (1 << bits) - 1
    return format(int(val) & mask, f"0{bits // 4}x")


def quantize_input(x_float, input_shift=4):
    """Quantize float32 ECG beat samples to signed INT8 at scale 2^input_shift."""
    q = np.round(np.asarray(x_float, dtype=np.float64) * (1 << input_shift))
    return np.clip(q, -128, 127).astype(np.int8)


def conv1d_layer1_hw(
    x_int8,
    w_int8,
    bias_int16,
    right_shift=6,
    rounding="trunc",
    return_intermediates=False,
):
    """
    Bit-exact hardware arithmetic model of Conv1D Layer 1.

    Parameters
    ----------
    x_int8 : array-like of shape (180,), int8
    w_int8 : array-like of shape (5, 16), int8
    bias_int16 : array-like of shape (16,), int16
    right_shift : int (default 6, matching right_shift_amount=6)
    rounding : 'trunc' (floor >> 6, matches calibrate_layer1.py) or 'round_half_up'
    """
    x = np.asarray(x_int8, dtype=np.int64)
    w = np.asarray(w_int8, dtype=np.int64)
    b = np.asarray(bias_int16, dtype=np.int64)

    assert x.shape == (IN_LEN,), f"Expected input shape ({IN_LEN},), got {x.shape}"
    assert w.shape == (KERNEL_SIZE, OUT_CH), f"Expected weight shape ({KERNEL_SIZE}, {OUT_CH}), got {w.shape}"
    assert b.shape == (OUT_CH,), f"Expected bias shape ({OUT_CH},), got {b.shape}"
    assert int(x.min()) >= -128 and int(x.max()) <= 127
    assert int(w.min()) >= -128 and int(w.max()) <= 127
    assert int(b.min()) >= -32768 and int(b.max()) <= 32767

    mac_acc = np.zeros((OUT_LEN, OUT_CH), dtype=np.int32)
    biased_acc = np.zeros((OUT_LEN, OUT_CH), dtype=np.int32)
    post_relu = np.zeros((OUT_LEN, OUT_CH), dtype=np.int32)
    out_int8 = np.zeros((OUT_LEN, OUT_CH), dtype=np.int8)

    for t in range(OUT_LEN):
        for c in range(OUT_CH):
            # Models rtl/mac_pe.v: 5 cycles of signed INT8 * INT8 -> signed INT32 acc
            acc = 0
            for k in range(KERNEL_SIZE):
                prod = int(x[t + k]) * int(w[k, c])
                assert -16384 <= prod <= 16384
                acc += prod
            assert -(1 << 31) <= acc < (1 << 31)

            # Bias addition at accumulator scale (2^9)
            acc_b = acc + int(b[c])
            assert -(1 << 31) <= acc_b < (1 << 31)

            # ReLU
            relu_val = acc_b if acc_b > 0 else 0

            # Requantization shift (2^9 -> 2^3 via right_shift=6)
            if rounding == "trunc":
                shifted = relu_val >> right_shift
            elif rounding == "round_half_up":
                bias_round = 1 << (right_shift - 1) if right_shift > 0 else 0
                shifted = (relu_val + bias_round) >> right_shift
            else:
                raise ValueError(f"Unknown rounding mode: {rounding}")

            # Saturation / overflow clamp to signed INT8 positive range [0, 127]
            clamped = 127 if shifted > 127 else shifted

            mac_acc[t, c] = acc
            biased_acc[t, c] = acc_b
            post_relu[t, c] = relu_val
            out_int8[t, c] = clamped

    if return_intermediates:
        return out_int8, {
            "mac_acc": mac_acc,
            "biased_acc": biased_acc,
            "post_relu": post_relu,
        }
    return out_int8


def write_vector_bundle(name, x_int8, w_int8, bias_int16, right_shift, description):
    """Compute golden outputs and save hex input + output + 32-bit trace files."""
    out_int8, trace = conv1d_layer1_hw(
        x_int8, w_int8, bias_int16, right_shift=right_shift,
        rounding="trunc", return_intermediates=True
    )
    os.makedirs(OUT_DIR, exist_ok=True)

    in_path = os.path.join(OUT_DIR, f"{name}_in.mem")
    out_path = os.path.join(OUT_DIR, f"{name}_out.mem")
    acc_path = os.path.join(OUT_DIR, f"{name}_biased_acc.mem")

    with open(in_path, "w") as f:
        for v in x_int8:
            f.write(to_hex(v, 8) + "\n")

    # Flatten order: (t, c_out), so c_out varies fastest (addr = t * 16 + c_out)
    with open(out_path, "w") as f:
        for v in out_int8.flatten():
            f.write(to_hex(v, 8) + "\n")

    with open(acc_path, "w") as f:
        for v in trace["biased_acc"].flatten():
            f.write(to_hex(v, 32) + "\n")

    sat_count = int(((trace["post_relu"] >> right_shift) > 127).sum())
    neg_biased = int((trace["biased_acc"] < 0).sum())
    summary = {
        "name": name,
        "description": description,
        "input_len": int(len(x_int8)),
        "output_count": int(out_int8.size),
        "input_min": int(x_int8.min()),
        "input_max": int(x_int8.max()),
        "biased_acc_min": int(trace["biased_acc"].min()),
        "biased_acc_max": int(trace["biased_acc"].max()),
        "post_relu_max": int(trace["post_relu"].max()),
        "output_min": int(out_int8.min()),
        "output_max": int(out_int8.max()),
        "saturated_to_127_count": sat_count,
        "relu_zeroed_count": neg_biased,
        "in_file": in_path,
        "out_file": out_path,
        "biased_acc_file": acc_path,
    }
    return summary


def build_boundary_vector():
    """Construct an explicit 180-sample deterministic vector exercising
    sign combinations, zero taps, shift boundaries, and saturation."""
    x = np.zeros(IN_LEN, dtype=np.int8)
    # Region 1 (samples 0..19): small values +1, -1, 0, +4, -4
    x[0:20] = np.array([1, -1, 0, 4, -4] * 4, dtype=np.int8)
    # Region 2 (samples 20..39): max positive +127 and max negative -128 ramps
    x[20:30] = 127
    x[30:40] = -128
    # Region 3 (samples 40..59): alternating extremes +127, -128
    x[40:60] = np.array([127, -128] * 10, dtype=np.int8)
    # Region 4 (samples 60..179): deterministic pseudo-random INT8 pattern
    rng = np.random.default_rng(42)
    x[60:180] = rng.integers(-128, 128, size=120, dtype=np.int8)
    return x


def main():
    shifts = load_shifts()
    input_shift = shifts["input_shift"]
    right_shift = shifts["right_shift_amount"]
    acc_shift = shifts["accumulator_shift"]
    output_shift = shifts["output_shift"]
    assert acc_shift - right_shift == output_shift

    w_flat = read_mem_signed(WEIGHTS_MEM, 8)
    b_vals = read_mem_signed(BIAS_MEM, 16)
    w_int8 = np.array(w_flat, dtype=np.int8).reshape((KERNEL_SIZE, OUT_CH))
    bias_int16 = np.array(b_vals, dtype=np.int16)

    # Cross-check loaded .mem files against int8_quantized.npz if present (read-only)
    if os.path.exists("weights/int8_quantized.npz"):
        q = np.load("weights/int8_quantized.npz")
        assert np.array_equal(w_int8, q["conv1d_w"][:, 0, :]), "Weight .mem mismatch!"
        expected_b = np.round(q["conv1d_bias"] * (1 << acc_shift)).astype(np.int16)
        assert np.array_equal(bias_int16, expected_b), "Bias .mem mismatch!"
        assert int(q["x_shift"]) == input_shift
        assert int(q["conv1d_shift"]) == shifts["weight_shift"]

    d2 = np.load(DS2_NPZ)
    X2, y2, r2 = d2["X"], d2["y"], d2["rec"]

    vectors = [
        ("vec0_ds2_beat0", quantize_input(X2[0], input_shift),
         f"DS2 beat 0 (record {int(r2[0])}, class N)"),
        ("vec1_ds2_beat6_sveb", quantize_input(X2[6], input_shift),
         f"DS2 beat 6 (record {int(r2[6])}, class S / SVEB)"),
        ("vec2_ds2_beat1905_veb", quantize_input(X2[1905], input_shift),
         f"DS2 beat 1905 (record {int(r2[1905])}, class V / VEB)"),
        ("vec3_ds2_beat36715_peak", quantize_input(X2[36715], input_shift),
         f"DS2 beat 36715 (record {int(r2[36715])}, peak DS2 post-ReLU=6710 -> 104)"),
        ("vec4_zeros", np.zeros(IN_LEN, dtype=np.int8),
         "All-zero input vector: tests pure bias + ReLU behavior across all 16 filters"),
        ("vec5_extremes_alt", np.array([127, -128] * (IN_LEN // 2), dtype=np.int8),
         "Alternating +127/-128 extremes: tests signed MAC, overflow clamp to 127, and ReLU"),
        ("vec6_boundary_mixed", build_boundary_vector(),
         "Directed mixed/boundary pattern: small taps, +127/-128 blocks, and seeded INT8"),
    ]

    manifest = {
        "shifts": shifts,
        "dimensions": {
            "in_len": IN_LEN,
            "kernel_size": KERNEL_SIZE,
            "stride": 1,
            "padding": "valid",
            "out_len": OUT_LEN,
            "out_channels": OUT_CH,
            "outputs_per_beat": OUT_LEN * OUT_CH,
        },
        "rounding": "trunc (arithmetic floor >> right_shift_amount for non-negative post_relu)",
        "vectors": [],
    }

    for name, x_q, desc in vectors:
        summary = write_vector_bundle(name, x_q, w_int8, bias_int16, right_shift, desc)
        manifest["vectors"].append(summary)
        print(
            f"{name:26s} | in=[{summary['input_min']:4d}, {summary['input_max']:4d}] "
            f"| acc=[{summary['biased_acc_min']:6d}, {summary['biased_acc_max']:6d}] "
            f"| out=[{summary['output_min']:3d}, {summary['output_max']:3d}] "
            f"| sat127={summary['saturated_to_127_count']:4d} "
            f"| relu0={summary['relu_zeroed_count']:4d}"
        )

    manifest_path = os.path.join(OUT_DIR, "manifest.json")
    with open(manifest_path, "w") as f:
        json.dump(manifest, f, indent=2)
    print(f"\nGenerated {len(vectors)} deterministic test vector bundles in {OUT_DIR}/")
    print(f"Manifest written to {manifest_path}")


if __name__ == "__main__":
    main()


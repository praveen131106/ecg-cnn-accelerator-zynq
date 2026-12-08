"""
Export INT8 weights to .mem files for $readmemh.

Loads weights/int8_quantized.npz (from quantize_int8.py) and writes one
.mem file per layer - one hex byte per line, two's complement, in
numpy's default flatten order (last axis fastest). This exact order is
what the RTL address generator must reproduce: a mismatch here throws
no error, it just silently reads the wrong weight for every position.

Biases are NOT exported here - see the note in the project chat. A
bias needs the accumulator's combined scale (input_shift + weight_shift),
which is only fixed once each layer's RTL sets its output shift. Bias
export happens together with that layer's RTL, not before it.

Run from the project root:
    python python/export_weights.py
"""

import os
import numpy as np

WEIGHTS_IN = "weights/int8_quantized.npz"
MEM_DIR = "weights/mem"
META_OUT = "weights/layer_shapes.txt"

LAYERS = ['conv1d', 'conv1d_1', 'conv1d_2', 'dense', 'dense_1', 'dense_2']


def to_hex(val):
    """int8 value -> 2-hex-digit two's complement string, e.g. -1 -> 'ff'."""
    return format(int(val) & 0xFF, '02x')


def write_mem(path, flat_int8):
    with open(path, 'w') as f:
        for v in flat_int8:
            f.write(to_hex(v) + "\n")


def verify_roundtrip(path, original_flat):
    """Read the file back and confirm the first few values decode to
    exactly what was written, catching sign or byte-order mistakes now
    instead of after RTL is built against a bad file."""
    with open(path) as f:
        lines = [l.strip() for l in f.readlines()[:5]]
    for i, line in enumerate(lines):
        v = int(line, 16)
        if v >= 128:
            v -= 256   # undo two's complement back to signed
        if v != int(original_flat[i]):
            return False
    return True


if __name__ == "__main__":
    data = np.load(WEIGHTS_IN)
    os.makedirs(MEM_DIR, exist_ok=True)

    meta = [
        "Layer weight shapes and flatten order, for writing RTL address generators.",
        "Flatten order: numpy default (C-order) - LAST axis varies fastest.",
        "  Conv1D shape (K, C_in, C_out): C_out fastest, then C_in, then K slowest.",
        "  Dense   shape (in, out):        out fastest, then in slowest.",
        "",
    ]

    total = 0
    for name in LAYERS:
        w = data[f"{name}_w"]
        shift = int(data[f"{name}_shift"])
        flat = w.flatten()

        mem_path = f"{MEM_DIR}/{name}_weights.mem"
        write_mem(mem_path, flat)
        ok = verify_roundtrip(mem_path, flat)

        line = (f"{name}: shape={tuple(w.shape)}  count={flat.size}  "
               f"shift={shift}  file={mem_path}  roundtrip={'OK' if ok else 'FAILED'}")
        meta.append(line)
        print(line)
        if not ok:
            raise RuntimeError(f"{name}: roundtrip check failed - do not proceed")
        total += flat.size

    meta.append(f"\ntotal weights: {total}  ({total/1024:.2f} KB - "
               f"comfortably fits in ZedBoard BRAM)")

    with open(META_OUT, 'w') as f:
        f.write("\n".join(meta) + "\n")

    print(f"\ntotal: {total} weights, {total/1024:.2f} KB")
    print(f"shapes and flatten order documented in {META_OUT}")
    print("all roundtrip checks passed")

"""
Generate test vectors for every G2 layer testbench and the G3 network testbench.

Every expected value comes from python/golden_model.py (its primitives or its forward pass).
  G2 per layer : subset rows 0-199 (real beats; layer input = golden output of the previous layer)
                 + directed corner vectors (saturation, all-negative, accumulator extremes, zeros, random)
                 + for dense_2: the DS2 beats whose two top logits tie (argmax tie rule)
  G3 network   : subset rows 0-1999 (raw INT8 beat + 4 RR features in, 5 logits + class out)

Files: tb/vectors/<layer>/in.mem (8-bit hex), exp.mem (32-bit hex), info.txt
Run from the project root:
    .venv/bin/python scripts/gen_vectors.py
"""
import os
import sys
import numpy as np

sys.path.insert(0, "python")
import golden_model as g  # noqa: E402

VDIR = "tb/vectors"
P, q = g.load_params()
W, B, SH, SC = P['w'], P['bias'], P['shifts'], P['scales']
rng = np.random.default_rng(2026)

rows = [l.split() for l in open("results/subset_indices.txt") if not l.startswith("#")]
sub = np.array([int(r[1]) for r in rows])
d2 = np.load("data/processed/ds2.npz")
x_all, r_all = g.quantize_inputs(d2['X'][sub], d2['R'][sub], q)
_, _, L = g.forward(x_all[:200], r_all[:200], P, keep=True)


def h8(v):
    return format(int(v) & 0xFF, "02x")


def h32(v):
    return format(int(v) & 0xFFFFFFFF, "08x")


def corners(shape, w0):
    """Directed inputs. w0 = the weights that feed output 0 at position 0 (same shape)."""
    s = (w0 >= 0)
    out = {
        "sat127":   np.full(shape, 127),
        "allneg":   np.full(shape, -128),
        "negrand":  rng.integers(-128, 0, size=shape),
        "zeros":    np.zeros(shape, dtype=np.int64),
        "randfull": rng.integers(-128, 128, size=shape),
    }
    mx = rng.integers(-128, 128, size=shape)
    mn = mx.copy()
    sl = tuple(slice(0, n) for n in w0.shape)
    mx[sl] = np.where(s, 127, -128)
    mn[sl] = np.where(s, -128, 127)
    out["accmax_o0"], out["accmin_o0"] = mx, mn
    return out


def write(name, ins, exps, names, accs, extra=""):
    os.makedirs(f"{VDIR}/{name}", exist_ok=True)
    with open(f"{VDIR}/{name}/in.mem", "w") as f:
        for v in ins:
            f.writelines(h8(x) + "\n" for x in np.ravel(v))
    with open(f"{VDIR}/{name}/exp.mem", "w") as f:
        for v in exps:
            f.writelines(h32(x) + "\n" for x in np.ravel(v))
    insz, outsz = np.ravel(ins[0]).size, np.ravel(exps[0]).size
    info = [f"layer {name}: {len(ins)} vectors, {insz} inputs and {outsz} expected words each",
            f"vectors 0..199 = subset rows 0..199; then: {', '.join(names[200:])}"]
    for nm, e, a in zip(names[200:], exps[200:], accs[200:]):
        e = np.ravel(e)
        info.append(f"  {nm:12s} outputs==127: {int((e == 127).sum()):5d}  outputs==0: {int((e == 0).sum()):5d}"
                    f"  acc+bias range [{int(a.min())}, {int(a.max())}]")
    real_acc = np.concatenate([np.ravel(a) for a in accs[:200]])
    info.append(f"  real beats acc+bias range [{int(real_acc.min())}, {int(real_acc.max())}], "
                f"outputs==127 total: {int(sum((np.ravel(e) == 127).sum() for e in exps[:200]))}")
    info += [extra] if extra else []
    open(f"{VDIR}/{name}/info.txt", "w").write("\n".join(info) + "\n")
    print("\n".join(info))
    return len(ins)


def conv_case(name, n, real_in):
    w, b, r = W[n], B[n], SH[n]
    shape = real_in.shape[1:]
    cs = corners(shape, w[:, :, 0])
    ins = list(real_in) + list(cs.values())
    names = [f"row{i}" for i in range(200)] + list(cs)
    exps, accs = [], []
    for x in ins:
        acc = g.conv_acc(np.asarray(x, dtype=np.int64)[None], w, b)
        exps.append(g.maxpool2(g.requant(acc, r))[0])
        accs.append(acc)
    return write(name, ins, exps, names, accs)


def dense_case(name, n, real_in, scales, relu=True, extra_vecs=None):
    w, b = W[n], B[n]
    cs = corners((w.shape[0],), w[:, 0])
    ins = list(real_in) + list(cs.values())
    names = [f"row{i}" for i in range(200)] + list(cs)
    if extra_vecs:
        for k, v in extra_vecs.items():
            ins.append(v)
            names.append(k)
    exps, accs = [], []
    for x in ins:
        acc = g.mixed_dense_acc(np.asarray(x, dtype=np.int64)[None], scales, w, b)
        if relu:
            exps.append(g.requant(acc, SH[n])[0])
        else:
            exps.append(np.append(acc[0], int(np.argmax(acc[0]))))   # 5 logits + class
        accs.append(acc)
    return write(name, ins, exps, names, accs), names, exps


if __name__ == "__main__":
    # generic engine reproducing layer 1 (with the pool fused in)
    conv_case("conv1g", "conv1d", x_all[:200][:, :, None])
    conv_case("conv2", "conv1d_1", L['conv1d_pool'])
    conv_case("conv3", "conv1d_2", L['conv1d_1_pool'])
    dense_case("dense", "dense", L['flatten'], SC['dense_in'] * 640)
    dense_case("dense_rr", "dense_1", r_all[:200], SC['dense_1_in'])

    # concat: dense (flatten in) + dense_1 (rr in) -> one 48-entry buffer
    cf = corners((640,), W['dense'][:, 0])
    cr = corners((4,), W['dense_1'][:, 0])
    ins, exps, accs, names = [], [], [], []
    for i in range(200):
        ins.append(np.concatenate([L['flatten'][i], r_all[i]]))
        exps.append(L['concat'][i])
        accs.append(np.concatenate([L['dense_acc'][i], L['dense_1_acc'][i]]))
        names.append(f"row{i}")
    for k in cf:
        a = g.mixed_dense_acc(cf[k][None], SC['dense_in'] * 640, W['dense'], B['dense'])
        a1 = g.mixed_dense_acc(cr[k][None], SC['dense_1_in'], W['dense_1'], B['dense_1'])
        ins.append(np.concatenate([cf[k], cr[k]]))
        exps.append(np.concatenate([g.requant(a, SH['dense'])[0], g.requant(a1, SH['dense_1'])[0]]))
        accs.append(np.concatenate([a[0], a1[0]]))
        names.append(k)
    write("concat", ins, exps, names, accs)

    # dense_2 + argmax, plus the real DS2 beats whose top two logits tie
    xa, ra = g.quantize_inputs(d2['X'], d2['R'], q)
    logits, _ = g.forward_batched(xa, ra, P)
    s = np.sort(logits, axis=1)
    tie_idx = np.where(s[:, -1] == s[:, -2])[0]
    _, _, Lt = g.forward(xa[tie_idx], ra[tie_idx], P, keep=True)
    ties = {f"tie_ds2_{int(i)}": Lt['concat'][j] for j, i in enumerate(tie_idx)}
    tie_txt = "tie beats (DS2 index: logits -> class): " + "; ".join(
        f"{int(i)}: {logits[i].tolist()} -> {int(np.argmax(logits[i]))}" for i in tie_idx)
    dense_case("dense2", "dense_2", L['concat'], SC['dense_2_in'], relu=False, extra_vecs=ties)
    with open(f"{VDIR}/dense2/info.txt", "a") as f:
        f.write(tie_txt + "\n")
    print(tie_txt)

    # G3 network vectors: rows 0..1999
    _, pred_all = g.forward_batched(x_all, r_all, P)
    lg_all, _ = g.forward_batched(x_all, r_all, P)
    os.makedirs(f"{VDIR}/network", exist_ok=True)
    with open(f"{VDIR}/network/in.mem", "w") as f:
        for i in range(len(sub)):
            f.writelines(h8(v) + "\n" for v in np.concatenate([x_all[i], r_all[i]]))
    with open(f"{VDIR}/network/exp.mem", "w") as f:
        for i in range(len(sub)):
            f.writelines(h32(v) + "\n" for v in np.append(lg_all[i], pred_all[i]))
    open(f"{VDIR}/network/info.txt", "w").write(
        f"network: {len(sub)} beats = subset rows 0..{len(sub) - 1}; in = 180 beat bytes + 4 RR bytes; "
        f"exp = 5 logits + class\n")
    print(f"network: {len(sub)} beats written")

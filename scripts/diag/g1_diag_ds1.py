# Diagnostic only (DS1). Not part of the deliverable model.
import os, sys, numpy as np
os.environ["TF_CPP_MIN_LOG_LEVEL"]="3"
sys.path.insert(0, "python")
import golden_model as g, quantize_int8 as qi
from tensorflow import keras
P, q = g.load_params()
d1 = np.load("data/processed/ds1.npz"); rr = np.load("data/processed/rr_norm.npz")
rng = np.random.default_rng(7); idx = np.sort(rng.choice(len(d1['X']), 3000, replace=False))
X, R = d1['X'][idx], d1['R'][idx]
x_int, r_int = g.quantize_inputs(X, R, q)
# --- q_model (same construction as quantize_int8.py) with intermediate outputs
model = keras.models.load_model(qi.MODEL_PATH); L = {l.name: l for l in model.layers}
qm = keras.models.clone_model(model); qm.set_weights(model.get_weights())
for c, b in zip(qi.CONV_NAMES, qi.BN_NAMES):
    w, bb = L[c].get_weights(); wf, bf = qi.fold_bn(w, bb, L[b]); _, _, wd = qi.quantize_layer(wf, c, [])
    qm.get_layer(c).set_weights([wd, bf]); s = L[b].get_weights()[0].shape
    qm.get_layer(b).set_weights([np.ones(s), np.zeros(s), np.zeros(s), np.ones(s)])
for dn in qi.DENSE_NAMES:
    w, bb = L[dn].get_weights(); _, _, wd = qi.quantize_layer(w, dn, []); qm.get_layer(dn).set_weights([wd, bb])
names = ['re_lu','max_pooling1d','re_lu_1','max_pooling1d_1','re_lu_2','max_pooling1d_2','dense','dense_1','dense_2']
sub = keras.Model(qm.inputs, [qm.get_layer(n).output for n in names])
Xq = x_int / 16.0; Rq = r_int / (2.0 ** np.array(q['r_shift']))
outs = dict(zip(names, sub.predict([Xq[..., None], Rq], verbose=0, batch_size=256)))
qpred = outs['dense_2'].argmax(1)
def run(mode):
    if mode == 'round':
        g.requant = lambda acc, r: np.minimum((np.maximum(acc, 0) + ((1 << r) >> 1)) >> r, 127)
    else:
        g.requant = lambda acc, r: np.minimum(np.maximum(acc, 0) >> r, 127)
    lay = {k: [] for k in ['conv1d_relu','conv1d_pool','conv1d_1_relu','conv1d_1_pool','conv1d_2_relu','conv1d_2_pool','dense','dense_1','pred']}
    for i in range(0, len(x_int), 1000):
        _, _, Ld = g.forward(x_int[i:i+1000], r_int[i:i+1000], P, keep=True)
        for k in lay: lay[k].append(Ld[k])
    return {k: np.concatenate(v) for k, v in lay.items()}
sc = P['scales']
pairs = [('conv1d_relu','re_lu','conv1d_out'),('conv1d_pool','max_pooling1d','conv1d_out'),
         ('conv1d_1_relu','re_lu_1','conv1d_1_out'),('conv1d_1_pool','max_pooling1d_1','conv1d_1_out'),
         ('conv1d_2_relu','re_lu_2','conv1d_2_out'),('conv1d_2_pool','max_pooling1d_2','conv1d_2_out'),
         ('dense','dense','dense_out'),('dense_1','dense_1','dense_1_out')]
for mode in ['floor', 'round']:
    G = run(mode)
    print(f"\n== mode={mode}: DS1 3k beats: pred agreement vs q_model = {100*(G['pred']==qpred).mean():.2f}%  "
          f"acc golden={100*(G['pred']==d1['y'][idx]).mean():.2f}%  acc q_model={100*(qpred==d1['y'][idx]).mean():.2f}%")
    for gk, fk, sk in pairs:
        lsb = 2.0 ** -sc[sk]; e = (G[gk] * lsb - outs[fk]).astype(np.float32); sat = (G[gk] == 127).mean()
        cor = np.corrcoef((G[gk]*lsb).ravel(), outs[fk].ravel())[0, 1]
        print(f"  {gk:14s} LSB={lsb:.4f}  mean err={e.mean()/lsb:+.3f} LSB  rms={np.sqrt((e**2).mean())/lsb:.3f} LSB  corr={cor:.5f}  sat127={100*sat:.3f}%")

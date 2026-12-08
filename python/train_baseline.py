"""
Train the baseline 1-D CNN with RR features. Inter-patient evaluation.

Changes from v3, and why:
  1. VAL_RECORDS no longer contains both RBBB records (118 and 124).
     Holding out both removed nearly all right-bundle-branch-block beats
     from training, so the model called validation N beats "V" and the
     selection metric became meaningless. A patient-wise split must
     preserve morphology coverage, not just class counts.
  2. Two balanced branches. The conv path is bottlenecked to 32 features
     and the RR path is expanded to 16, so timing information is about a
     third of the classifier input instead of 4 values out of 644.
  3. SpatialDropout1D in the conv stack. v3 hit 0.976 training accuracy
     within 17 epochs; the model was memorising training patients.
  4. Model selection uses macro F1 over N, S and V only. F (388 beats,
     genuinely ambiguous) and Q (7 beats) are unlearnable here and add
     noise to the selection signal. They are still reported in full.

Run from the project root:
    python python/train_baseline.py
"""

import os
import numpy as np
import tensorflow as tf
from tensorflow import keras
from tensorflow.keras import layers, regularizers
from sklearn.utils.class_weight import compute_class_weight

DATA_DIR = "data/processed"
MODEL_OUT = "models/baseline_fp32.keras"
RESULT_OUT = "results/fp32_reference.txt"

CLASSES = ['N', 'S', 'V', 'F', 'Q']
SELECT_ON = [0, 1, 2]              # N, S, V - the classes the paper reports

# 124 keeps some RBBB in validation while 118 stays in training.
# 220 and 223 carry SVEB; 209 (SVEB-rich) is deliberately left in training.
VAL_RECORDS = [124, 220, 223]

RR_MIN, RR_MAX = 0.25, 2.00
WEIGHT_POWER = 0.75
WEIGHT_CAP = 12.0

SEED = 42
np.random.seed(SEED)
tf.random.set_seed(SEED)


def load(name):
    d = np.load(f"{DATA_DIR}/{name}.npz")
    return d['X'], d['R'], d['y'], d['rec']


def build_model(input_len=180, n_rr=4, n_classes=5):
    sig_in = keras.Input(shape=(input_len, 1), name="signal")
    rr_in = keras.Input(shape=(n_rr,), name="rr")

    # Morphology branch
    x = layers.Conv1D(16, 5, padding='valid')(sig_in)
    x = layers.BatchNormalization()(x)
    x = layers.ReLU()(x)
    x = layers.MaxPooling1D(2)(x)
    x = layers.SpatialDropout1D(0.2)(x)

    x = layers.Conv1D(32, 5, padding='valid')(x)
    x = layers.BatchNormalization()(x)
    x = layers.ReLU()(x)
    x = layers.MaxPooling1D(2)(x)
    x = layers.SpatialDropout1D(0.2)(x)

    x = layers.Conv1D(32, 3, padding='valid')(x)
    x = layers.BatchNormalization()(x)
    x = layers.ReLU()(x)
    x = layers.MaxPooling1D(2)(x)

    x = layers.Flatten()(x)
    x = layers.Dropout(0.4)(x)
    x = layers.Dense(32, activation='relu',
                     kernel_regularizer=regularizers.l2(1e-4))(x)

    # Timing branch - kept comparable in width so RR is not drowned out
    r = layers.Dense(16, activation='relu')(rr_in)

    z = layers.Concatenate()([x, r])          # 48 features
    z = layers.Dropout(0.3)(z)
    out = layers.Dense(n_classes, activation='softmax',
                       kernel_regularizer=regularizers.l2(1e-4))(z)

    return keras.Model(inputs=[sig_in, rr_in], outputs=out)


def per_class_f1(y_true, y_pred, idx):
    tp = int(((y_true == idx) & (y_pred == idx)).sum())
    fp = int(((y_true != idx) & (y_pred == idx)).sum())
    fn = int(((y_true == idx) & (y_pred != idx)).sum())
    if tp + fn == 0:
        return None
    prec = tp / (tp + fp) if (tp + fp) else 0.0
    rec = tp / (tp + fn)
    return 2 * prec * rec / (prec + rec) if (prec + rec) else 0.0


def macro_f1(y_true, y_pred, classes=None):
    idxs = classes if classes is not None else range(len(CLASSES))
    vals = [f for f in (per_class_f1(y_true, y_pred, i) for i in idxs)
            if f is not None]
    return float(np.mean(vals)) if vals else 0.0


class BestF1(keras.callbacks.Callback):
    def __init__(self, val_x, val_y, patience=20):
        super().__init__()
        self.val_x, self.val_y = val_x, val_y
        self.patience = patience
        self.best, self.best_weights, self.wait = -1.0, None, 0

    def on_epoch_end(self, epoch, logs=None):
        pred = self.model.predict(self.val_x, verbose=0).argmax(axis=1)
        score = macro_f1(self.val_y, pred, SELECT_ON)
        s_f1 = per_class_f1(self.val_y, pred, 1)
        v_f1 = per_class_f1(self.val_y, pred, 2)
        flag = ""
        if score > self.best:
            self.best, self.wait = score, 0
            self.best_weights = self.model.get_weights()
            flag = "  <- best"
        else:
            self.wait += 1
            if self.wait >= self.patience:
                print(f"    stopping; best NSV macro F1 {self.best:.4f}")
                self.model.stop_training = True
        print(f"    NSV F1={score:.4f}  S_F1={s_f1 or 0:.3f}  "
              f"V_F1={v_f1 or 0:.3f}{flag}")

    def on_train_end(self, logs=None):
        if self.best_weights is not None:
            self.model.set_weights(self.best_weights)


def report(y_true, y_pred, title, fh=None):
    n = len(CLASSES)
    cm = np.zeros((n, n), dtype=np.int64)
    for t, p in zip(y_true, y_pred):
        cm[t, p] += 1

    lines = [f"\n{title}", "\nConfusion matrix (rows = true, cols = predicted)"]
    lines.append("      " + "".join(f"{c:>8}" for c in CLASSES))
    for i, c in enumerate(CLASSES):
        lines.append(f"{c:>4}  " + "".join(f"{v:>8}" for v in cm[i]))

    acc = np.trace(cm) / cm.sum()
    lines.append(f"\nOverall accuracy: {100 * acc:.2f}%")
    lines.append(f"Macro F1 (N,S,V): {macro_f1(y_true, y_pred, SELECT_ON):.4f}")
    lines.append(f"\n{'Class':>6}{'Support':>10}{'Sens %':>10}{'PPV %':>10}")
    for i, c in enumerate(CLASSES):
        tp, support, predicted = cm[i, i], cm[i].sum(), cm[:, i].sum()
        sens = 100.0 * tp / support if support else float('nan')
        ppv = 100.0 * tp / predicted if predicted else float('nan')
        lines.append(f"{c:>6}{support:>10}{sens:>10.2f}{ppv:>10.2f}")

    text = "\n".join(lines)
    print(text)
    if fh:
        fh.write(text + "\n")
    return cm


if __name__ == "__main__":
    X1, R1, y1, r1 = load("ds1")
    X2, R2, y2, r2 = load("ds2")

    val_mask = np.isin(r1, VAL_RECORDS)
    Xtr, Rtr, ytr = X1[~val_mask], R1[~val_mask], y1[~val_mask]
    Xva, Rva, yva = X1[val_mask], R1[val_mask], y1[val_mask]

    print(f"train {len(ytr)} | val {len(yva)} (patients {VAL_RECORDS}) "
          f"| test {len(y2)}")
    print("  val class counts:",
          {CLASSES[i]: int((yva == i).sum()) for i in range(5)})

    Rtr_c = np.clip(Rtr, RR_MIN, RR_MAX)
    rr_mean, rr_std = Rtr_c.mean(axis=0), Rtr_c.std(axis=0) + 1e-8
    print(f"\nrr_mean = {np.round(rr_mean, 4)}\nrr_std  = {np.round(rr_std, 4)}")

    def prep(X, R):
        return [X[..., np.newaxis],
                (np.clip(R, RR_MIN, RR_MAX) - rr_mean) / rr_std]

    tr, va, te = prep(Xtr, Rtr), prep(Xva, Rva), prep(X2, R2)

    present = np.unique(ytr)
    balanced = compute_class_weight('balanced', classes=present, y=ytr)
    weights = {int(c): float(min(w ** WEIGHT_POWER, WEIGHT_CAP))
               for c, w in zip(present, balanced)}
    print("class weights:", {CLASSES[k]: round(v, 2) for k, v in weights.items()})

    model = build_model()
    model.compile(optimizer=keras.optimizers.Adam(1e-3),
                  loss='sparse_categorical_crossentropy',
                  metrics=['accuracy'])
    model.summary()

    model.fit(tr, ytr,
              validation_data=(va, yva),
              epochs=100, batch_size=128,
              class_weight=weights,
              callbacks=[BestF1(va, yva, patience=20),
                         keras.callbacks.ReduceLROnPlateau(
                             monitor='loss', factor=0.5,
                             patience=6, min_lr=1e-5)],
              verbose=2)

    os.makedirs("models", exist_ok=True)
    os.makedirs("results", exist_ok=True)
    model.save(MODEL_OUT)
    np.savez(f"{DATA_DIR}/rr_norm.npz",
             mean=rr_mean, std=rr_std, rr_min=RR_MIN, rr_max=RR_MAX)
    print(f"\nsaved {MODEL_OUT}")

    with open(RESULT_OUT, "w") as fh:
        fh.write("Floating-point reference. INT8 and RTL are compared to this.\n")
        fh.write(f"rr_min={RR_MIN} rr_max={RR_MAX}\n")
        fh.write(f"rr_mean = {rr_mean.tolist()}\n")
        fh.write(f"rr_std  = {rr_std.tolist()}\n")
        report(yva, model.predict(va, verbose=0).argmax(axis=1),
               "=== VALIDATION (held-out DS1 patients) ===", fh)
        report(y2, model.predict(te, verbose=0).argmax(axis=1),
               "=== TEST: DS2 INTER-PATIENT (headline result) ===", fh)

    print(f"\nreference written to {RESULT_OUT}")

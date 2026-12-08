"""
Build the inter-patient ECG beat dataset from MIT-BIH, with RR features.

Implements the De Chazal DS1/DS2 patient-independent split, the AAMI EC57
five-class mapping, and four RR-interval features per beat.

The RR features are what make SVEB detectable: a supraventricular ectopic
beat has near-normal morphology and is distinguished mainly by arriving
early. A morphology-only window cannot separate SVEB from N.

Run from the project root:
    python python/build_dataset.py
"""

import os
import numpy as np
import wfdb
from scipy.signal import butter, filtfilt

DATA_DIR = "data/mitdb"
OUT_DIR = "data/processed"

FS = 360           # MIT-BIH sampling rate, Hz
BEFORE = 90        # samples before the R-peak
AFTER = 90         # samples after  -> 180 total = 0.5 s
CHANNEL = 0        # lead MLII in almost every record
LOCAL_WIN = 10     # beats averaged for the local RR mean

# De Chazal et al. 2004, IEEE TBME 51(7):1196-1206
DS1 = [101, 106, 108, 109, 112, 114, 115, 116, 118, 119, 122,
       124, 201, 203, 205, 207, 208, 209, 215, 220, 223, 230]

DS2 = [100, 103, 105, 111, 113, 117, 121, 123, 200, 202, 210,
       212, 213, 214, 219, 221, 222, 228, 231, 232, 233, 234]

# Records 102, 104, 107, 217 are excluded: paced beats (AAMI EC57)

AAMI = {
    'N': 'N', 'L': 'N', 'R': 'N', 'e': 'N', 'j': 'N',
    'A': 'S', 'a': 'S', 'J': 'S', 'S': 'S',
    'V': 'V', 'E': 'V',
    'F': 'F',
    '/': 'Q', 'f': 'Q', 'Q': 'Q',
}

CLASSES = ['N', 'S', 'V', 'F', 'Q']
CLASS_IDX = {c: i for i, c in enumerate(CLASSES)}


def bandpass(sig, fs=FS, lo=0.5, hi=40.0, order=3):
    """Remove baseline wander (below 0.5 Hz) and high-frequency noise."""
    nyq = fs / 2.0
    b, a = butter(order, [lo / nyq, hi / nyq], btype='band')
    return filtfilt(b, a, sig)


def rr_features(peaks):
    """
    Four RR features per beat, in seconds:
      0 previous RR    - time since the last beat (prematurity lives here)
      1 next RR        - time to the next beat (compensatory pause)
      2 local RR mean  - average over the last LOCAL_WIN beats
      3 global RR mean - average over the whole record
    """
    peaks = np.asarray(peaks, dtype=np.float64)
    n = len(peaks)
    if n < 2:
        return np.zeros((n, 4), dtype=np.float64)

    rr = np.diff(peaks) / FS          # rr[i] = peaks[i+1] - peaks[i]

    prev_rr = np.empty(n)
    next_rr = np.empty(n)
    prev_rr[1:] = rr
    prev_rr[0] = rr[0]
    next_rr[:-1] = rr
    next_rr[-1] = rr[-1]

    local = np.empty(n)
    for i in range(n):
        lo = max(0, i - LOCAL_WIN)
        local[i] = prev_rr[lo:i + 1].mean()

    glob = np.full(n, rr.mean())

    return np.stack([prev_rr, next_rr, local, glob], axis=1)


def load_record(rec_id):
    """Return (beats, rr, labels) for one record."""
    path = os.path.join(DATA_DIR, str(rec_id))
    record = wfdb.rdrecord(path)
    ann = wfdb.rdann(path, 'atr')

    sig = bandpass(record.p_signal[:, CHANNEL])

    # RR features are computed over ALL annotated beats first, so the timing
    # context stays correct even where a beat is later dropped at the edges.
    keep = [i for i, s in enumerate(ann.symbol) if s in AAMI]
    peaks_all = ann.sample[keep]
    symbols = [ann.symbol[i] for i in keep]
    rr_all = rr_features(peaks_all)

    beats, rrs, labels = [], [], []
    for k, (sample, symbol) in enumerate(zip(peaks_all, symbols)):
        start, end = sample - BEFORE, sample + AFTER
        if start < 0 or end > len(sig):
            continue

        seg = sig[start:end]
        std = seg.std()
        if std < 1e-8:
            continue
        seg = (seg - seg.mean()) / std

        beats.append(seg)
        rrs.append(rr_all[k])
        labels.append(CLASS_IDX[AAMI[symbol]])

    return (np.array(beats, dtype=np.float32),
            np.array(rrs, dtype=np.float32),
            np.array(labels, dtype=np.int64))


def build(record_ids, name):
    all_beats, all_rr, all_labels, all_records = [], [], [], []

    for rec_id in record_ids:
        beats, rr, labels = load_record(rec_id)
        all_beats.append(beats)
        all_rr.append(rr)
        all_labels.append(labels)
        all_records.append(np.full(len(labels), rec_id, dtype=np.int64))
        print(f"  record {rec_id}: {len(labels):6d} beats")

    X = np.concatenate(all_beats)
    R = np.concatenate(all_rr)
    y = np.concatenate(all_labels)
    r = np.concatenate(all_records)

    os.makedirs(OUT_DIR, exist_ok=True)
    np.savez_compressed(os.path.join(OUT_DIR, f"{name}.npz"),
                        X=X, R=R, y=y, rec=r)

    print(f"\n{name}: {len(y)} beats, signal {X.shape}, rr {R.shape}")
    for i, c in enumerate(CLASSES):
        n = int((y == i).sum())
        print(f"  {c}: {n:6d}  ({100.0 * n / len(y):5.2f}%)")

    # Sanity check: SVEB should show a shorter mean previous-RR than N.
    print("  mean previous-RR by class (seconds):")
    for i, c in enumerate(CLASSES):
        m = (y == i)
        if m.sum():
            print(f"    {c}: {R[m, 0].mean():.3f}")
    print()
    return X, R, y, r


if __name__ == "__main__":
    print("Building DS1 (training)")
    X1, R1, y1, r1 = build(DS1, "ds1")

    print("Building DS2 (testing)")
    X2, R2, y2, r2 = build(DS2, "ds2")

    overlap = set(np.unique(r1)) & set(np.unique(r2))
    assert not overlap, f"PATIENT LEAK: {overlap}"
    print("Inter-patient split verified: no patient in both DS1 and DS2.")

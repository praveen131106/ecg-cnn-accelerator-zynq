import wfdb

# Read ECG record 100
rec = wfdb.rdrecord("data/mitdb/100")

# Read annotation file
ann = wfdb.rdann("data/mitdb/100", "atr")

print("Signal Shape:", rec.p_signal.shape)

print("First 20 Beat Labels:")
print(ann.symbol[:20])
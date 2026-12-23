import numpy as np

def normalize_signal(samples):
    x = np.asarray(samples, dtype=float)
    peak = np.max(np.abs(x)) if x.size else 0
    return x / peak if peak > 0 else x

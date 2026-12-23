import numpy as np

def rms_dbfs(samples):
    """Returns dBFS, not calibrated dB SPL."""
    x = np.asarray(samples, dtype=float)
    if x.size == 0:
        return float("-inf")
    rms = float(np.sqrt(np.mean(x*x)))
    return 20.0 * np.log10(max(rms, 1e-12))

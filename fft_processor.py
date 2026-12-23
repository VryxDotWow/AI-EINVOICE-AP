import numpy as np

def spectrum(samples, sample_rate: int):
    x = np.asarray(samples, dtype=float)
    if x.size < 2:
        return np.array([]), np.array([])
    x = x - np.mean(x)
    window = np.hanning(len(x))
    spec = np.abs(np.fft.rfft(x * window))
    freqs = np.fft.rfftfreq(len(x), 1.0 / sample_rate)
    return freqs, spec

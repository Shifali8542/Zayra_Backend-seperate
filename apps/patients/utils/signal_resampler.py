# apps/patients/utils/signal_resampler.py
"""
Single responsibility: resample ECG signals to a fixed 500 Hz.
PTB Diagnostic = 1000 Hz, PTB-XL = 500 Hz, CPSC = 500 Hz.
Model needs fixed input size so everything must be 500 Hz.
"""
import numpy as np
from scipy.signal import resample_poly
from math import gcd


TARGET_FS = 500  # Hz — fixed for entire pipeline


def resample_signal(signal: np.ndarray, original_fs: int) -> np.ndarray:
    """
    Resample a multi-lead ECG signal to TARGET_FS (500 Hz).

    Args:
        signal:      shape (num_samples, num_leads)
        original_fs: original sampling rate in Hz

    Returns:
        resampled signal shape (new_num_samples, num_leads)
    """
    if original_fs == TARGET_FS:
        return signal

    divisor = gcd(TARGET_FS, original_fs)
    up   = TARGET_FS   // divisor
    down = original_fs // divisor

    # resample_poly works on axis=0 (time axis)
    return resample_poly(signal, up, down, axis=0)
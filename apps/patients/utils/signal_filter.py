# apps/patients/utils/signal_filter.py
"""
Single responsibility: clean ECG signals.
  - Bandpass filter 0.5–40 Hz  (removes drift + muscle noise)
  - Baseline wander removal via PyWavelets
    ⚠ Strategy doc says: do NOT use simple high-pass here —
      it destroys the ST segment shape which is the MI feature.
"""
import numpy as np
import pywt
from scipy.signal import butter, filtfilt


# ─── Bandpass filter ──────────────────────────────────────────

def bandpass_filter(signal: np.ndarray, fs: int,
                    lowcut: float = 0.5, highcut: float = 40.0) -> np.ndarray:
    """
    Apply 4th-order Butterworth bandpass filter to all leads.

    Args:
        signal:  shape (num_samples, num_leads)
        fs:      sampling rate in Hz
        lowcut:  lower frequency cutoff (Hz)
        highcut: upper frequency cutoff (Hz)

    Returns:
        filtered signal, same shape
    """
    nyq = 0.5 * fs
    low  = lowcut  / nyq
    high = highcut / nyq
    b, a = butter(4, [low, high], btype="band")
    # filtfilt = zero-phase (no time delay) — important for ST morphology
    return filtfilt(b, a, signal, axis=0)


# ─── Baseline wander removal via wavelets ────────────────────

def remove_baseline_wander(signal: np.ndarray,
                            wavelet: str = "db4",
                            level: int = 9) -> np.ndarray:
    """
    Remove baseline wander using wavelet decomposition.

    How it works:
      1. Decompose the signal into wavelet coefficients.
      2. Zero out the lowest-frequency approximation coefficients
         (those represent the slow baseline drift).
      3. Reconstruct — the slow drift is gone, ST shape preserved.

    Why NOT simple high-pass filter:
      A high-pass filter's phase response at very low frequencies
      can distort the ST segment even while removing the drift.
      Wavelet decomposition avoids this entirely.

    Args:
        signal:  shape (num_samples, num_leads)
        wavelet: wavelet family (db4 is standard for ECG)
        level:   decomposition level (9 is right for 500 Hz ECG)

    Returns:
        baseline-corrected signal, same shape
    """
    corrected = np.zeros_like(signal)
    for lead_idx in range(signal.shape[1]):
        lead = signal[:, lead_idx]
        coeffs = pywt.wavedec(lead, wavelet, level=level)
        # Zero out the approximation (lowest freq = baseline drift)
        coeffs[0] = np.zeros_like(coeffs[0])
        corrected[:, lead_idx] = pywt.waverec(coeffs, wavelet)[:len(lead)]
    return corrected
# apps/patients/utils/beat_segmenter.py
"""
Single responsibility: detect R-peaks and cut individual beats.

Strategy doc spec:
  - R-peak detection: Pan-Tompkins (via neurokit2)
  - Beat window: 300ms before R-peak + 500ms after R-peak
  - At 500 Hz: 150 samples before + 250 samples after = 400 samples total
  - Output per beat: shape (num_leads, 400)

Why 400 samples?
  300ms before = 150 samples @ 500Hz — captures P wave
  500ms after  = 250 samples @ 500Hz — captures QRS + ST + T wave
  ST segment and T wave are the ischemia signature.
"""
import numpy as np
import neurokit2 as nk
from typing import Tuple, List


# Beat window at 500 Hz
PRE_R_SAMPLES  = 150   # 300ms before R-peak
POST_R_SAMPLES = 250   # 500ms after  R-peak
BEAT_LENGTH    = PRE_R_SAMPLES + POST_R_SAMPLES   # = 400 samples


def detect_r_peaks(lead_signal: np.ndarray, fs: int) -> np.ndarray:
    """
    Detect R-peak positions using Pan-Tompkins algorithm via neurokit2.

    Args:
        lead_signal: 1D array — Lead II signal (best for R-peak detection)
        fs:          sampling rate (should be 500 after resampling)

    Returns:
        r_peaks: 1D array of sample indices where R-peaks occur
    """
    cleaned   = nk.ecg_clean(lead_signal, sampling_rate=fs)
    _, info   = nk.ecg_peaks(cleaned, sampling_rate=fs, method="pantompkins1985")
    r_peaks   = info.get("ECG_R_Peaks", np.array([]))
    return np.array(r_peaks, dtype=int)


def segment_beats(
    signal: np.ndarray,
    r_peaks: np.ndarray,
    num_samples: int,
) -> Tuple[np.ndarray, List[int]]:
    """
    Cut individual beats from a multi-lead signal around each R-peak.

    Args:
        signal:      shape (num_samples, num_leads) — full recording
        r_peaks:     1D array of R-peak sample indices
        num_samples: total samples in signal (used for boundary check)

    Returns:
        beats:      shape (num_beats, num_leads, BEAT_LENGTH=400)
        valid_rpeak_indices: list of R-peak indices that produced valid beats
    """
    num_leads = signal.shape[1]
    beats     = []
    valid_rpeaks = []

    for r in r_peaks:
        start = r - PRE_R_SAMPLES
        end   = r + POST_R_SAMPLES

        # Skip beats that touch the signal boundary
        if start < 0 or end > num_samples:
            continue

        beat = signal[start:end, :]          # shape (400, num_leads)
        beat = beat.T                         # shape (num_leads, 400)
        beats.append(beat)
        valid_rpeaks.append(int(r))

    if len(beats) == 0:
        return np.empty((0, num_leads, BEAT_LENGTH)), []

    return np.stack(beats, axis=0), valid_rpeaks  # shape (N, num_leads, 400)


def get_lead_ii_index(channel_names: list) -> int:
    """Return index of Lead II. Falls back to index 1 if not found."""
    names_lower = [n.lower() for n in channel_names]
    if "ii" in names_lower:
        return names_lower.index("ii")
    return min(1, len(channel_names) - 1)
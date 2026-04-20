# apps/patients/utils/preprocessing_pipeline.py
"""
Single responsibility: orchestrate the full Step 4 pipeline for one ECGRecord.

Pipeline order (matches strategy doc exactly):
  A → Load raw signal via wfdb
  B → Resample to 500 Hz
  C → Bandpass filter 0.5–40 Hz
  D → Remove baseline wander (wavelet)
  E → Per-lead normalize (training-split stats)
  F → Detect R-peaks + segment beats
  G → Return result dict for saving to DB

This file contains NO Django model imports.
It is pure signal processing — testable without running the server.
"""
import numpy as np
import wfdb
from typing import Dict, Any

from .signal_resampler  import resample_signal, TARGET_FS
from .signal_filter     import bandpass_filter, remove_baseline_wander
from .signal_normalizer import compute_normalization_stats, normalize_signal
from .beat_segmenter    import detect_r_peaks, segment_beats, get_lead_ii_index


def run_preprocessing_pipeline(
    file_path: str,
    use_normalization_stats: Dict[str, Any] = None,
) -> Dict[str, Any]:
    """
    Run the full Step 4 preprocessing pipeline on one ECG file.

    Args:
        file_path:
            Path to ECG file (without extension — wfdb adds .dat/.hea).
        use_normalization_stats:
            Optional dict with keys "mean" and "std" (numpy arrays).
            If provided → use these stats for normalization (val/test records).
            If None     → compute stats from this signal itself (train records).

    Returns dict with keys:
        beats         → np.ndarray shape (num_beats, num_leads, 400)
        num_beats     → int
        num_leads     → int
        beat_length   → int (always 400)
        sampling_rate → int (always 500 after resample)
        norm_mean     → np.ndarray shape (num_leads,) — save for val/test use
        norm_std      → np.ndarray shape (num_leads,)
        r_peaks       → list of int — sample indices of valid R-peaks
        original_fs   → int — original sampling rate before resample
        channel_names → list of str
        error         → str or None
    """
    result = {
        "beats": None,
        "num_beats": 0,
        "num_leads": 0,
        "beat_length": 400,
        "sampling_rate": TARGET_FS,
        "norm_mean": None,
        "norm_std": None,
        "r_peaks": [],
        "original_fs": None,
        "channel_names": [],
        "error": None,
    }

    # ── A: Load raw signal ────────────────────────────────────
    try:
        record        = wfdb.rdrecord(file_path)
        signal        = record.p_signal          # shape (num_samples, num_leads)
        original_fs   = int(record.fs)
        channel_names = list(record.sig_name)
    except Exception as e:
        result["error"] = f"Could not read ECG file: {str(e)}"
        return result

    result["original_fs"]   = original_fs
    result["channel_names"] = channel_names

    # Replace NaN values that some wfdb files contain
    signal = np.nan_to_num(signal, nan=0.0)

    # ── B: Resample to 500 Hz ─────────────────────────────────
    try:
        signal = resample_signal(signal, original_fs)
    except Exception as e:
        result["error"] = f"Resampling failed: {str(e)}"
        return result

    num_samples, num_leads = signal.shape
    result["num_leads"] = num_leads

    # ── C: Bandpass filter 0.5–40 Hz ─────────────────────────
    try:
        signal = bandpass_filter(signal, fs=TARGET_FS)
    except Exception as e:
        result["error"] = f"Bandpass filter failed: {str(e)}"
        return result

    # ── D: Baseline wander removal (wavelet) ─────────────────
    try:
        signal = remove_baseline_wander(signal)
    except Exception as e:
        result["error"] = f"Baseline wander removal failed: {str(e)}"
        return result

    # ── E: Per-lead normalization ─────────────────────────────
    try:
        if use_normalization_stats:
            mean = np.array(use_normalization_stats["mean"])
            std  = np.array(use_normalization_stats["std"])
        else:
            mean, std = compute_normalization_stats(signal)

        signal = normalize_signal(signal, mean, std)
        result["norm_mean"] = mean.tolist()
        result["norm_std"]  = std.tolist()
    except Exception as e:
        result["error"] = f"Normalization failed: {str(e)}"
        return result

    # ── F: R-peak detection + beat segmentation ───────────────
    try:
        lead_ii_idx = get_lead_ii_index(channel_names)
        lead_ii     = signal[:, lead_ii_idx]
        r_peaks     = detect_r_peaks(lead_ii, fs=TARGET_FS)

        if len(r_peaks) == 0:
            result["error"] = "No R-peaks detected in Lead II"
            return result

        beats, valid_rpeaks = segment_beats(signal, r_peaks, num_samples)

        if beats.shape[0] == 0:
            result["error"] = "No valid beats could be segmented"
            return result

        result["beats"]     = beats
        result["num_beats"] = beats.shape[0]
        result["r_peaks"]   = valid_rpeaks

    except Exception as e:
        result["error"] = f"Beat segmentation failed: {str(e)}"
        return result

    return result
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
import os
import numpy as np
import wfdb
import scipy.io
from typing import Dict, Any


def _load_record(file_path: str):
    """
    Load ECG signal via wfdb. Falls back to scipy.io for CPSC/Georgia .mat files.
    Returns (signal_array, header) where signal is shape (num_samples, num_leads).
    """
    # ── Attempt 1: standard wfdb read (works for PTB + PTB-XL) ──
    try:
        record = wfdb.rdrecord(file_path)
        return record.p_signal, record
    except Exception:
        pass

    # ── Attempt 2: scipy .mat read (works for CPSC + Georgia) ───
    mat_path = file_path + ".mat"
    if not os.path.exists(mat_path):
        raise FileNotFoundError(f"No .mat file found at {mat_path}")

    mat = scipy.io.loadmat(mat_path)

    # Both CPSC and Georgia store signal under key 'val'
    # shape in file: (num_leads, num_samples) → transpose to (num_samples, num_leads)
    raw = mat["val"]
    signal = raw.T.astype(float)

    # ── Read .hea header manually for fs + channel names ────────
    fs = 500            # safe default
    channel_names = [f"lead_{i}" for i in range(signal.shape[1])]
    adc_gain = None
    baseline = None

    hea_path = file_path + ".hea"
    if os.path.exists(hea_path):
        with open(hea_path) as f:
            lines = f.readlines()

        # Line 0: "record_name num_leads fs num_samples"
        header_parts = lines[0].strip().split()
        try:
            fs = int(header_parts[2])
        except (IndexError, ValueError):
            pass

        # Lines 1..num_leads: signal info — extract gain, baseline, name
        gains, baselines, names = [], [], []
        for line in lines[1:signal.shape[1] + 1]:
            parts = line.strip().split()
            if len(parts) < 3:
                break
            try:
                # format: filename format gain(units)/baseline(skew) ...
                gain_part = parts[2]
                if "/" in gain_part:
                    g, b = gain_part.split("/")
                    gains.append(float(g.replace("mV", "").replace("uV", "")))
                    baselines.append(float(b))
                else:
                    gains.append(float(gain_part.replace("mV", "").replace("uV", "")))
                    baselines.append(0.0)
            except ValueError:
                gains.append(1000.0)
                baselines.append(0.0)
            # last token on signal line is usually the lead name
            names.append(parts[-1] if len(parts) >= 9 else f"lead_{len(names)}")

        if names:
            channel_names = names
        if gains:
            adc_gain = gains
            baseline = baselines

    # ── Convert raw ADC → physical units (mV) ───────────────────
    # Without this, amplitude is wrong and normalization breaks
    if adc_gain and baseline:
            for i in range(signal.shape[1]):
                g = float(adc_gain[i]) if i < len(adc_gain) else 1000.0
                b = float(baseline[i]) if i < len(baseline) else 0.0
                if g != 0:
                    signal[:, i] = (signal[:, i] - b) / g
                # if g == 0 leave the column as-is rather than producing inf

    # ── Build a minimal header-like object ───────────────────────
    class _MinimalHeader:
        pass

    header = _MinimalHeader()
    header.fs = fs
    header.sig_name = channel_names
    header.n_sig = signal.shape[1]
    header.sig_len = signal.shape[0]

    return signal, header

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

   # A: Load raw signal 
    try:
        signal, record = _load_record(file_path)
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
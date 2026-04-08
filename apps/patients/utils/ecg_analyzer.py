"""
ECG Signal Analyzer
Computes heart rate, HRV, and other metrics from ECG signals.
Uses NeuroKit2 for accurate R-peak detection.
"""
import numpy as np
from typing import Dict, Any, Optional, List


def analyze_ecg_signal(
    signal: np.ndarray,
    sampling_rate: int = 1000,
) -> Dict[str, Any]:
    """
    Analyze a complete ECG signal and return clinical metrics.

    Args:
        signal: 1D numpy array of ECG samples (typically Lead II)
        sampling_rate: Samples per second (Hz)

    Returns:
        Dictionary with heart rate, HRV, peak count, etc.
    """
    result = {
        "heart_rate_bpm": None,
        "heart_rate_min": None,
        "heart_rate_max": None,
        "hrv_ms": None,
        "num_beats": 0,
        "rhythm": "Unknown",
        "quality_score": None,
        "r_peaks": [],
    }

    if signal is None or len(signal) < sampling_rate:
        return result

    try:
        import neurokit2 as nk

        # Process the ECG signal
        signals, info = nk.ecg_process(signal, sampling_rate=sampling_rate)

        # Get R-peak positions (where the heart beats happened)
        r_peaks = info.get("ECG_R_Peaks", [])
        result["num_beats"] = len(r_peaks)
        result["r_peaks"] = r_peaks.tolist() if hasattr(r_peaks, "tolist") else list(r_peaks)

        # Heart rate (instantaneous over time)
        if "ECG_Rate" in signals.columns:
            heart_rates = signals["ECG_Rate"].dropna()
            if len(heart_rates) > 0:
                result["heart_rate_bpm"] = round(float(heart_rates.mean()), 1)
                result["heart_rate_min"] = round(float(heart_rates.min()), 1)
                result["heart_rate_max"] = round(float(heart_rates.max()), 1)

        # HRV (Heart Rate Variability) — RMSSD method
        if len(r_peaks) >= 3:
            try:
                hrv = nk.hrv_time(r_peaks, sampling_rate=sampling_rate, show=False)
                if "HRV_RMSSD" in hrv.columns:
                    rmssd = hrv["HRV_RMSSD"].iloc[0]
                    if not np.isnan(rmssd):
                        result["hrv_ms"] = round(float(rmssd), 1)
            except Exception:
                pass

        # Signal quality
        if "ECG_Quality" in signals.columns:
            quality = signals["ECG_Quality"].mean()
            if not np.isnan(quality):
                result["quality_score"] = round(float(quality), 2)

        # Rhythm classification (basic)
        result["rhythm"] = _classify_rhythm(result["heart_rate_bpm"])

    except Exception as e:
        print(f"ECG analysis error: {e}")

    return result


def compute_live_bpm(
    signal_chunk: np.ndarray,
    sampling_rate: int = 1000,
) -> Dict[str, Any]:
    """
    Quickly compute BPM from a small signal chunk for live streaming.
    Lightweight version of analyze_ecg_signal — fast enough for real-time.

    Args:
        signal_chunk: 1D numpy array of recent ECG samples
        sampling_rate: Samples per second (Hz)

    Returns:
        Dictionary with current BPM and beats detected
    """
    result = {
        "live_bpm": None,
        "beats_detected": 0,
    }

    # Need at least 2 seconds of data for reliable detection
    if signal_chunk is None or len(signal_chunk) < sampling_rate * 2:
        return result

    try:
        import neurokit2 as nk

        # Quick R-peak detection only
        cleaned = nk.ecg_clean(signal_chunk, sampling_rate=sampling_rate)
        peaks_info = nk.ecg_findpeaks(cleaned, sampling_rate=sampling_rate)
        r_peaks = peaks_info.get("ECG_R_Peaks", [])

        result["beats_detected"] = len(r_peaks)

        # Calculate BPM from peak-to-peak intervals
        if len(r_peaks) >= 2:
            intervals = np.diff(r_peaks)  # samples between peaks
            avg_interval_seconds = np.mean(intervals) / sampling_rate
            bpm = 60.0 / avg_interval_seconds
            # Sanity check (normal HR range 30-250 bpm)
            if 30 <= bpm <= 250:
                result["live_bpm"] = round(float(bpm))

    except Exception as e:
        print(f"Live BPM computation error: {e}")

    return result


def convert_raw_to_mv(
    signal: np.ndarray,
    adc_gain: float,
    baseline: float,
) -> np.ndarray:
    """
    Convert raw ADC integer samples to millivolts (mV).

    Formula: mV = (raw - baseline) / adc_gain

    Args:
        signal: Raw integer samples from PTB file
        adc_gain: ADC gain from WFDB header (units per mV)
        baseline: Baseline offset from WFDB header

    Returns:
        numpy array in millivolts
    """
    return (signal.astype(np.float64) - baseline) / adc_gain


def _classify_rhythm(bpm: Optional[float]) -> str:
    """Basic rhythm classification based on heart rate."""
    if bpm is None:
        return "Unknown"
    if bpm < 60:
        return "Bradycardia"
    if bpm > 100:
        return "Tachycardia"
    return "Normal Sinus Rhythm"
"""
apps/patients/utils/ecg_annotator.py
=====================================
WHY THIS FILE EXISTS:
  Detects P, Q, R, S, T wave positions from a real ECG signal and returns
  their exact sample indices, timestamps, and amplitudes so the frontend
  can draw annotation markers directly on the waveform chart.

  Works with ALL 4 datasets:
    - PTB Diagnostic  (15-lead, 1000 Hz)
    - PTB-XL          (12-lead, 500 Hz)
    - CPSC            (12-lead, 500 Hz)
    - Georgia         (12-lead, 500 Hz)

  All 4 datasets are loaded via wfdb and stored as ECGRecord with file_path.
  This function receives an already-read numpy signal + sampling_rate, so
  it is completely dataset-agnostic.

HOW nk.ecg_delineate() WORKS:
  Step 1 — nk.ecg_clean()     → removes baseline wander + powerline noise
  Step 2 — nk.ecg_peaks()     → finds R peaks (the tallest spike per beat)
  Step 3 — nk.ecg_delineate() → from each R peak, searches left/right using
                                 Discrete Wavelet Transform (DWT) to find:
                                   P peak  → small bump before R
                                   Q valley → dip just before R
                                   S valley → dip just after R
                                   T peak  → bump after S
  Returns sample indices of every detected point in the signal array.

USED BY:
  apps/patients/views.py → patient_waveform_annotations()
"""

import numpy as np
from typing import Dict, Any, List, Optional


# Lead II variants — used ONLY for vitals (HR, HRV, rhythm, intervals).
# Vitals are computed from Lead II because it has the clearest PQRST morphology.
# Annotations (P/Q/R/S/T positions) are computed for ALL leads independently.
LEAD_II_VARIANTS = ["ii", "II", "2", "MLii", "MLII"]


def _select_vitals_lead_index(channel_names: List[str]) -> int:
    """
    Choose the best lead index for computing vitals (HR, HRV, intervals).
    Uses Lead II variants first — most reliable for rhythm analysis.
    Falls back to index 1 (position of Lead II in standard 12-lead order).
    Annotations run on ALL leads separately — this is only for vitals.
    """
    for preferred in LEAD_II_VARIANTS:
        if preferred in channel_names:
            return channel_names.index(preferred)
    return min(1, len(channel_names) - 1)


def _clean_peak_indices(raw_array: Any) -> List[int]:
    """
    Convert a NeuroKit2 peak array to a clean list of valid integer indices.
    Filters out None values and NaN values that NeuroKit2 returns when
    a wave is not detected in a particular beat.
    """
    if raw_array is None:
        return []
    result = []
    for v in raw_array:
        try:
            if v is not None and not np.isnan(float(v)) and int(v) > 0:
                result.append(int(v))
        except (TypeError, ValueError):
            continue
    return sorted(result)


def _build_annotation_points(
    indices: List[int],
    signal: np.ndarray,
    sampling_rate: int,
    downsample_factor: int,
) -> List[Dict[str, Any]]:
    """
    For each detected peak index, build a dict with:
      - sample_index  : adjusted for downsample so it maps directly to
                        the frontend waveform array (same factor used in /waveform/)
      - time_ms       : time in milliseconds from signal start
      - amplitude_mv  : actual mV value at that sample (for correct marker height)
    """
    points = []
    for idx in indices:
        if idx >= len(signal):
            continue
        points.append({
            "sample_index": idx // downsample_factor,
            "time_ms": round((idx / sampling_rate) * 1000, 2),
            "amplitude_mv": round(float(signal[idx]), 5),
        })
    return points


def get_ecg_annotations(
    signals: np.ndarray,
    channel_names: List[str],
    sampling_rate: int,
    downsample_factor: int = 4,
) -> Dict[str, Any]:
    """
    Main entry point. Accepts the full multi-lead signal matrix and returns
    PQRST annotation points for EVERY lead independently.

    Args:
        signals          : 2D numpy array shape (num_samples, num_channels)
                           — exactly what wfdb.rdsamp() or rdrecord().p_signal gives
        channel_names    : list of lead name strings e.g. ["i","ii","iii",...]
        sampling_rate    : Hz — varies by dataset (1000 for PTB, 500 for others)
        downsample_factor: must match the downsample factor used in /waveform/
                           so frontend array indices align correctly

    Returns:
        Dict with:
          annotations_per_lead  → { "ii": { "P": [...], "Q": [...], ... }, "v1": {...}, ... }
          wave_counts_per_lead  → { "ii": { "P": 42, "Q": 40, ... }, "v1": {...}, ... }
          vitals                → computed once from Lead II (most reliable for HR/HRV)
          vitals_lead           → which lead was used for vitals
          errors                → { "lead_name": "error message" } for any failed leads
    """
    result = {
        "vitals_lead": None,
        "annotations_per_lead": {},
        "wave_counts_per_lead": {},
        "vitals": {
            "heart_rate_bpm": None,
            "heart_rate_min": None,
            "heart_rate_max": None,
            "hrv_ms": None,
            "rhythm": "Unknown",
            "pr_interval_ms": None,
            "qrs_duration_ms": None,
            "qt_interval_ms": None,
            "num_beats": 0,
            "quality_score": None,
        },
        "errors": {},
    }

    try:
        import neurokit2 as nk

        # ── 1. Pick vitals lead (Lead II — most reliable for HR/HRV) ────
        vitals_lead_index = _select_vitals_lead_index(channel_names)
        vitals_lead_name = channel_names[vitals_lead_index] if channel_names else "unknown"
        result["vitals_lead"] = vitals_lead_name

        # ── 2. Compute vitals ONCE from Lead II only ─────────────────────
        vitals_signal = signals[:, vitals_lead_index].astype(np.float64)
        result["vitals"] = _compute_vitals(vitals_signal, sampling_rate)

        # ── 3. Annotate EVERY lead independently ────────────────────────
        for lead_index, lead_name in enumerate(channel_names):
            lead_signal = signals[:, lead_index].astype(np.float64)
            annotations, wave_counts, error = _annotate_single_lead(
                lead_signal, sampling_rate, downsample_factor
            )
            result["annotations_per_lead"][lead_name] = annotations
            result["wave_counts_per_lead"][lead_name] = wave_counts
            if error:
                result["errors"][lead_name] = error

    except Exception as e:
        result["errors"]["global"] = f"Annotation pipeline failed: {str(e)}"

    return result


# ── Single-lead annotation helper ────────────────────────────────────────────

def _annotate_single_lead(
    lead_signal: np.ndarray,
    sampling_rate: int,
    downsample_factor: int,
) -> tuple:
    """
    Run full PQRST detection on one lead signal.
    Called once per lead inside get_ecg_annotations().
    Isolated so any failure on one lead does not affect other leads.

    Returns:
        annotations  : { "P": [...], "Q": [...], "R": [...], "S": [...], "T": [...] }
        wave_counts  : { "P": int, "Q": int, "R": int, "S": int, "T": int }
        error        : str if failed, None if success
    """
    empty_annotations = {"P": [], "Q": [], "R": [], "S": [], "T": []}
    empty_counts = {"P": 0, "Q": 0, "R": 0, "S": 0, "T": 0}

    try:
        import neurokit2 as nk

        # Clean → detect R peaks → delineate P, Q, S, T
        cleaned = nk.ecg_clean(lead_signal, sampling_rate=sampling_rate)
        _, peaks_info = nk.ecg_peaks(cleaned, sampling_rate=sampling_rate)
        r_peaks = peaks_info.get("ECG_R_Peaks", [])

        if len(r_peaks) == 0:
            return empty_annotations, empty_counts, "No R peaks detected"

        _, waves_dict = nk.ecg_delineate(
            cleaned,
            r_peaks,
            sampling_rate=sampling_rate,
            method="dwt",
            show=False,
        )

        # Extract clean indices
        p_indices = _clean_peak_indices(waves_dict.get("ECG_P_Peaks"))
        q_indices = _clean_peak_indices(waves_dict.get("ECG_Q_Peaks"))
        r_indices = _clean_peak_indices(r_peaks)
        s_indices = _clean_peak_indices(waves_dict.get("ECG_S_Peaks"))
        t_indices = _clean_peak_indices(waves_dict.get("ECG_T_Peaks"))

        annotations = {
            "P": _build_annotation_points(p_indices, lead_signal, sampling_rate, downsample_factor),
            "Q": _build_annotation_points(q_indices, lead_signal, sampling_rate, downsample_factor),
            "R": _build_annotation_points(r_indices, lead_signal, sampling_rate, downsample_factor),
            "S": _build_annotation_points(s_indices, lead_signal, sampling_rate, downsample_factor),
            "T": _build_annotation_points(t_indices, lead_signal, sampling_rate, downsample_factor),
        }
        wave_counts = {
            "P": len(p_indices),
            "Q": len(q_indices),
            "R": len(r_indices),
            "S": len(s_indices),
            "T": len(t_indices),
        }
        return annotations, wave_counts, None

    except Exception as e:
        return empty_annotations, empty_counts, str(e)


def _compute_vitals(
    lead_signal: np.ndarray,
    sampling_rate: int,
) -> Dict[str, Any]:
    """
    Compute HR, HRV, rhythm, intervals from one lead signal (always Lead II).
    Called once per request — vitals do not change per lead.

    Returns:
        vitals dict with heart_rate_bpm, hrv_ms, rhythm, intervals, etc.
    """
    vitals = {
        "heart_rate_bpm": None,
        "heart_rate_min": None,
        "heart_rate_max": None,
        "hrv_ms": None,
        "rhythm": "Unknown",
        "pr_interval_ms": None,
        "qrs_duration_ms": None,
        "qt_interval_ms": None,
        "num_beats": 0,
        "quality_score": None,
    }

    try:
        import neurokit2 as nk

        cleaned = nk.ecg_clean(lead_signal, sampling_rate=sampling_rate)
        signals_df, info = nk.ecg_process(lead_signal, sampling_rate=sampling_rate)
        r_peaks = info.get("ECG_R_Peaks", [])
        r_indices = _clean_peak_indices(r_peaks)
        vitals["num_beats"] = len(r_indices)

        # Heart rate
        if "ECG_Rate" in signals_df.columns:
            hr = signals_df["ECG_Rate"].dropna()
            if len(hr) > 0:
                vitals["heart_rate_bpm"] = round(float(hr.mean()), 1)
                vitals["heart_rate_min"] = round(float(hr.min()), 1)
                vitals["heart_rate_max"] = round(float(hr.max()), 1)

        # Signal quality
        if "ECG_Quality" in signals_df.columns:
            q = signals_df["ECG_Quality"].mean()
            if not np.isnan(q):
                vitals["quality_score"] = round(float(q), 2)

        # HRV
        if len(r_indices) >= 3:
            try:
                hrv = nk.hrv_time(r_indices, sampling_rate=sampling_rate, show=False)
                if "HRV_RMSSD" in hrv.columns:
                    rmssd = hrv["HRV_RMSSD"].iloc[0]
                    if not np.isnan(rmssd):
                        vitals["hrv_ms"] = round(float(rmssd), 1)
            except Exception:
                pass

        # Rhythm
        bpm = vitals["heart_rate_bpm"]
        if bpm is None:
            vitals["rhythm"] = "Unknown"
        elif bpm < 60:
            vitals["rhythm"] = "Bradycardia"
        elif bpm > 100:
            vitals["rhythm"] = "Tachycardia"
        else:
            vitals["rhythm"] = "Normal Sinus Rhythm"

        # Intervals — need delineation on same lead
        if len(r_indices) > 0:
            _, waves_dict = nk.ecg_delineate(
                cleaned, r_indices, sampling_rate=sampling_rate, method="dwt", show=False
            )
            p_idx = _clean_peak_indices(waves_dict.get("ECG_P_Peaks"))
            q_idx = _clean_peak_indices(waves_dict.get("ECG_Q_Peaks"))
            s_idx = _clean_peak_indices(waves_dict.get("ECG_S_Peaks"))
            t_idx = _clean_peak_indices(waves_dict.get("ECG_T_Peaks"))

            vitals["pr_interval_ms"] = _compute_avg_interval_ms(
                r_indices, p_idx, sampling_rate,
                direction="before", max_gap_samples=int(sampling_rate * 0.3)
            )
            vitals["qrs_duration_ms"] = _compute_qrs_duration_ms(
                r_indices, q_idx, s_idx, sampling_rate
            )
            vitals["qt_interval_ms"] = _compute_avg_interval_ms(
                r_indices, t_idx, sampling_rate,
                direction="after", max_gap_samples=int(sampling_rate * 0.6),
                anchor=q_idx, anchor_direction="before"
            )

    except Exception as e:
        vitals["rhythm"] = f"Error: {str(e)}"

    return vitals


# ── Interval helpers ──────────────────────────────────────────────────────────
def _compute_avg_interval_ms(
    r_peaks: List[int],
    wave_peaks: List[int],
    sampling_rate: int,
    direction: str,          # "before" (P→R) or "after" (R→T end)
    max_gap_samples: int,
    anchor: Optional[List[int]] = None,
    anchor_direction: Optional[str] = None,
) -> Optional[float]:
    """
    Compute average interval in ms between R peaks and a wave (P or T).
    direction='before' → wave must be before R (PR interval)
    direction='after'  → wave must be after R (for QT if anchor not given)
    anchor             → use Q onset instead of R for QT calculation
    """
    if not wave_peaks or not r_peaks:
        return None

    intervals = []
    start_list = anchor if anchor else r_peaks

    for r in r_peaks:
        if direction == "before":
            candidates = [w for w in wave_peaks if w < r and (r - w) <= max_gap_samples]
            if candidates:
                closest = max(candidates)
                intervals.append(r - closest)
        else:
            # For QT: find Q before R as start, find T after R as end
            if anchor and anchor_direction == "before":
                q_candidates = [q for q in anchor if q < r and (r - q) <= int(sampling_rate * 0.1)]
                t_candidates = [t for t in wave_peaks if t > r and (t - r) <= max_gap_samples]
                if q_candidates and t_candidates:
                    intervals.append(min(t_candidates) - max(q_candidates))
            else:
                candidates = [w for w in wave_peaks if w > r and (w - r) <= max_gap_samples]
                if candidates:
                    intervals.append(min(candidates) - r)

    if not intervals:
        return None
    return round(float(np.mean(intervals)) / sampling_rate * 1000, 1)


def _compute_qrs_duration_ms(
    r_peaks: List[int],
    q_peaks: List[int],
    s_peaks: List[int],
    sampling_rate: int,
) -> Optional[float]:
    """QRS duration = S peak - Q peak, averaged across beats."""
    if not q_peaks or not s_peaks or not r_peaks:
        return None

    durations = []
    for r in r_peaks:
        q_cands = [q for q in q_peaks if q < r and (r - q) <= int(sampling_rate * 0.1)]
        s_cands = [s for s in s_peaks if s > r and (s - r) <= int(sampling_rate * 0.1)]
        if q_cands and s_cands:
            durations.append(min(s_cands) - max(q_cands))

    if not durations:
        return None
    return round(float(np.mean(durations)) / sampling_rate * 1000, 1)
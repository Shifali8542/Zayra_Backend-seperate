"""
apps/patients/utils/signal_reader.py
======================================
WHY THIS FILE EXISTS:
  wfdb.rdsamp() fails on Georgia dataset records because their .hea
  file line 1 contains the record name WITH .mat extension:
      E00001.mat 12 500 5000 05-May-2020 14:50:55
  wfdb tries to parse "E00001.mat" as another record → "invalid syntax in record line"

  This module provides a unified read_ecg_record() function that:
    - Detects Georgia records (has a .mat file alongside .hea)
    - Reads Georgia signals via scipy.io.loadmat() directly
    - Falls back to wfdb.rdsamp() for PTB, PTB-XL, CPSC datasets
    - Returns a consistent (signals, fields) tuple for all 4 datasets

USED BY:
  apps/patients/views.py — replaces direct wfdb.rdsamp() / wfdb.rdrecord() calls
  apps/patients/utils/ecg_annotator.py — same interface
"""

import os
import numpy as np
from typing import Tuple, Dict, Any


def read_ecg_record(file_path: str) -> Tuple[np.ndarray, Dict[str, Any]]:
    """
    Read an ECG record from any of the 4 ZAYRA datasets.
    Returns (signals, fields) — same shape as wfdb.rdsamp().

    signals : np.ndarray shape (num_samples, num_channels) in physical units (mV)
    fields  : dict with keys: fs, sig_name, units, n_sig, sig_len

    Args:
        file_path: path WITHOUT extension — same as stored in ECGRecord.file_path
                   e.g. "/Users/.../Georgia/E00001"
                        "/Users/.../PTB-XL/records500/00001/HR00001"
    """
    mat_path = file_path + ".mat"
    hea_path = file_path + ".hea"

    # ── Georgia: has .mat file → use scipy, bypass wfdb ──────────────────────
    if os.path.exists(mat_path):
        return _read_georgia_mat(mat_path, hea_path)

    # ── PTB / PTB-XL / CPSC: standard wfdb format ────────────────────────────
    return _read_wfdb(file_path)


def _read_wfdb(file_path: str) -> Tuple[np.ndarray, Dict[str, Any]]:
    """Read PTB / PTB-XL / CPSC records using wfdb."""
    import wfdb
    signals, fields_raw = wfdb.rdsamp(file_path)
    fields = {
        "fs":       int(fields_raw.get("fs", 1000)),
        "sig_name": fields_raw.get("sig_name", []),
        "units":    fields_raw.get("units", []),
        "n_sig":    signals.shape[1] if signals.ndim == 2 else 1,
        "sig_len":  signals.shape[0],
    }
    return signals, fields


def _read_georgia_mat(mat_path: str, hea_path: str) -> Tuple[np.ndarray, Dict[str, Any]]:
    """
    Read Georgia .mat signal file directly using scipy.

    Georgia .mat stores ECG as a (12, num_samples) matrix under key "val".
    Signal is in raw ADC units — we convert to mV using gain from .hea.
    """
    from scipy.io import loadmat

    mat = loadmat(mat_path)

    # Georgia stores signal under key "val": shape (12, num_samples)
    if "val" not in mat:
        raise ValueError(f"Georgia .mat file missing 'val' key: {mat_path}")

    raw = mat["val"].astype(np.float64)       # (12, num_samples)
    signals = raw.T                            # → (num_samples, 12)

    # Parse .hea to get fs, gain, baseline, lead names
    fs, gains, baselines, sig_names = _parse_georgia_hea(hea_path, n_leads=signals.shape[1])

    # Convert ADC → mV per-lead — each lead has its own gain and baseline
    gains_arr     = np.array(gains,     dtype=np.float64)   # shape (n_leads,)
    baselines_arr = np.array(baselines, dtype=np.float64)   # shape (n_leads,)
    signals = (signals - baselines_arr) / gains_arr          # broadcasts correctly

    # Replace any inf/nan from bad gain values
    signals = np.nan_to_num(signals, nan=0.0, posinf=0.0, neginf=0.0)

    fields = {
        "fs":       fs,
        "sig_name": sig_names,
        "units":    ["mV"] * signals.shape[1],
        "n_sig":    signals.shape[1],
        "sig_len":  signals.shape[0],
    }
    return signals, fields


def _parse_georgia_hea(hea_path: str, n_leads: int) -> Tuple[int, float, float, list]:
    """
    Parse Georgia .hea file to extract sampling rate, ADC gain, baseline, lead names.

    .hea structure:
        Line 0:  E00001.mat 12 500 5000 05-May-2020 14:50:55
        Lines 1-12 (one per lead):
                 E00001.mat 16+24 1000/mV 16 0 -1716 51209 0 I
                 field positions: [0]=file [1]=fmt+offset [2]=gain/unit [3]=bits [4]=baseline [5]=first_val ... [8]=lead_name
    """
    # Standard 12-lead names in Georgia order
    DEFAULT_LEAD_NAMES = ["I", "II", "III", "aVR", "aVL", "aVF", "V1", "V2", "V3", "V4", "V5", "V6"]

    fs = 500          # Georgia standard
    gains_default    = [1000.0] * n_leads
    baselines_default = [0.0]   * n_leads

    sig_names = DEFAULT_LEAD_NAMES[:n_leads]

    if not os.path.exists(hea_path):
        return fs, gain, baseline, sig_names

    try:
        with open(hea_path, "r", encoding="utf-8", errors="ignore") as f:
            lines = f.readlines()

        # Line 0: get fs
        if lines:
            parts = lines[0].strip().split()
            if len(parts) >= 3:
                try:
                    fs = int(parts[2])
                except ValueError:
                    pass

        # Lines 1..n_leads: get gain, baseline, lead names
        gains = []
        baselines = []
        names = []
        for line in lines[1:n_leads + 1]:
            parts = line.strip().split()
            if len(parts) < 3:
                continue
            # Parse gain: "1000/mV" → 1000.0, or "1000" → 1000.0
            gain_str = parts[2].split("/")[0]
            try:
                gains.append(float(gain_str))
            except ValueError:
                gains.append(1000.0)

            # Baseline is field index 4 if present
            if len(parts) >= 5:
                try:
                    baselines.append(float(parts[4]))
                except ValueError:
                    baselines.append(0.0)
            else:
                baselines.append(0.0)

            # Lead name is last field
            names.append(parts[-1] if parts else DEFAULT_LEAD_NAMES[len(names)])

        if gains:
            gains_default = gains
        if baselines:
           baselines_default = baselines
        if names:
            sig_names = names[:n_leads]

    except Exception:
        pass  # return defaults if parsing fails

    return fs, gains_default, baselines_default, sig_names
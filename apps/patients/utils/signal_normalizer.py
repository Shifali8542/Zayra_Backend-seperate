# apps/patients/utils/signal_normalizer.py
"""
Single responsibility: per-lead z-score normalization.

CRITICAL RULE from strategy doc:
  Compute mean and std from TRAINING split ONLY.
  Apply those same constants to validation and test.
  Never refit on the full dataset.

This module provides:
  - compute_normalization_stats() → run once on training split
  - normalize_signal()            → apply saved stats to any signal
"""
import numpy as np
from typing import Tuple


def compute_normalization_stats(
    signal: np.ndarray,
) -> Tuple[np.ndarray, np.ndarray]:
    """
    Compute per-lead mean and std from a signal (training split only).

    Args:
        signal: shape (num_samples, num_leads)

    Returns:
        mean: shape (num_leads,)
        std:  shape (num_leads,)
    """
    mean = np.mean(signal, axis=0)          # shape (num_leads,)
    std  = np.std(signal,  axis=0)          # shape (num_leads,)
    std[std < 1e-8] = 1.0                   # guard against zero-std leads
    return mean, std


def normalize_signal(
    signal: np.ndarray,
    mean: np.ndarray,
    std: np.ndarray,
) -> np.ndarray:
    """
    Apply pre-computed mean/std normalization to a signal.

    Args:
        signal: shape (num_samples, num_leads)
        mean:   shape (num_leads,)  — from training split
        std:    shape (num_leads,)  — from training split

    Returns:
        normalized signal, same shape, zero mean + unit variance
    """
    return (signal - mean) / std
# apps/patients/utils/sqi_gate.py
"""
Single responsibility: load the trained SQI model and classify
each beat as CLEAN (True) or CORRUPTED (False).

This file is the runtime gate — it runs after beat segmentation
and before the main ischemia model.

Flow:
    beat tensor (12, 400)
        → SQIGate.is_clean()
            → True  → pass to main model
            → False → discard

The SQI model weights are loaded ONCE when the gate is first used
and kept in memory for all subsequent calls (no repeated disk reads).

Requires: checkpoints/sqi_model.pth to exist.
Create it by running: python manage.py train_sqi
"""

import os
import numpy as np
import torch
from django.conf import settings

from apps.patients.ml_models.sqi_cnn import SQICNN


# Default threshold — beats scoring above this are CLEAN
# Can be overridden in settings.py as SQI_THRESHOLD = 0.6
_DEFAULT_THRESHOLD = 0.5


def _get_checkpoint_path() -> str:
    """Return absolute path to sqi_model.pth."""
    return os.path.join(settings.BASE_DIR, "checkpoints", "sqi_model.pth")


class SQIGate:
    """
    Stateful gate that holds the loaded SQI model in memory.

    Usage (in preprocessing pipeline or preprocess_all command):

        gate = SQIGate()                     # loads model once
        for beat in beats:
            if gate.is_clean(beat):
                pass_to_main_model(beat)
    """

    def __init__(self, threshold: float = None):
        self.threshold = threshold or getattr(settings, "SQI_THRESHOLD", _DEFAULT_THRESHOLD)
        self._model = None
        self._device = torch.device("cpu")   # SQI runs on CPU — it is tiny

    def _load_model(self) -> None:
        """Load model weights from checkpoint. Called lazily on first use."""
        checkpoint_path = _get_checkpoint_path()
        if not os.path.exists(checkpoint_path):
            raise FileNotFoundError(
                f"SQI model not found at {checkpoint_path}.\n"
                "Run: python manage.py train_sqi"
            )
        model = SQICNN()
        model.load_state_dict(
            torch.load(checkpoint_path, map_location=self._device, weights_only=True)
        )
        model.eval()
        self._model = model

    def score(self, beat: np.ndarray) -> float:
        """
        Score one beat.

        Args:
            beat: shape (num_leads, 400) — numpy array, one beat

        Returns:
            float between 0.0 and 1.0
            0.0 = very likely corrupted
            1.0 = very likely clean
        """
        if self._model is None:
            self._load_model()

        # Add batch dimension and ensure exactly 12 leads
        # Some datasets (Georgia/CPSC) have 15 leads — trim or pad to 12
        beat_12 = beat[:12, :] if beat.shape[0] >= 12 else np.pad(
            beat, ((0, 12 - beat.shape[0]), (0, 0)), mode="constant"
        )
        tensor = torch.tensor(beat_12, dtype=torch.float32).unsqueeze(0)

        with torch.no_grad():
            score = self._model(tensor).item()   # scalar float

        return score

    def is_clean(self, beat: np.ndarray) -> bool:
        """
        Returns True if beat is clean, False if corrupted.

        Args:
            beat: shape (num_leads, 400)
        """
        return self.score(beat) >= self.threshold

    def filter_beats(
        self,
        beats: np.ndarray,
    ) -> tuple[np.ndarray, list[int], list[int]]:
        """
        Filter a full batch of beats from one ECG recording.

        Args:
            beats: shape (num_beats, num_leads, 400)

        Returns:
            clean_beats:        shape (n_clean, num_leads, 400)
            clean_indices:      list of original indices that passed
            corrupted_indices:  list of original indices that were discarded
        """
        clean_beats = []
        clean_indices = []
        corrupted_indices = []

        for i, beat in enumerate(beats):
            if self.is_clean(beat):
                clean_beats.append(beat)
                clean_indices.append(i)
            else:
                corrupted_indices.append(i)

        if clean_beats:
            return np.stack(clean_beats, axis=0), clean_indices, corrupted_indices

        # All beats corrupted — return empty array with correct shape
        num_leads = beats.shape[1] if beats.ndim == 3 else 12
        return np.empty((0, num_leads, 400), dtype=np.float32), [], corrupted_indices

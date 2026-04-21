# apps/patients/ml_models/sqi_cnn.py
"""
Single responsibility: define the SQI 1D CNN architecture.

What it does:
  Takes one ECG beat (12 leads × 400 samples) and outputs a
  quality score between 0.0 and 1.0.

  0.0 = corrupted (flat line, clipping, motion burst, power noise)
  1.0 = clean     (normal ECG wave shape — usable for training)

Why 1D CNN:
  The filter slides along the TIME axis (400 samples).
  It learns what normal ECG wave shapes look like
  vs what corruption patterns look like.
  It has zero knowledge of ischemia or diagnosis.

This model is trained ONCE (offline) and never retrained.
Saved to: checkpoints/sqi_model.pth
"""

import torch
import torch.nn as nn


class SQIConvBlock(nn.Module):
    """
    One Conv1D block: Conv → BatchNorm → ReLU.
    Reused 3 times in the main model.
    """
    def __init__(self, in_channels: int, out_channels: int, kernel_size: int = 7):
        super().__init__()
        self.block = nn.Sequential(
            nn.Conv1d(
                in_channels,
                out_channels,
                kernel_size=kernel_size,
                padding=kernel_size // 2,   # same padding — output length = input length
            ),
            nn.BatchNorm1d(out_channels),
            nn.ReLU(inplace=True),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.block(x)


class SQICNN(nn.Module):
    """
    Lightweight 1D CNN for ECG beat quality classification.

    Input shape:  (batch, 12, 400)   — 12 leads, 400 time samples
    Output shape: (batch, 1)         — quality score 0.0 to 1.0

    Architecture:
        Conv block 1: 12  → 32  channels
        Conv block 2: 32  → 64  channels
        Conv block 3: 64  → 128 channels
        GlobalAvgPool: collapses time dimension → (batch, 128)
        Dense + Sigmoid: → (batch, 1)

    Total parameters: ~55,000 — trains in minutes on CPU.
    """

    def __init__(self):
        super().__init__()

        self.encoder = nn.Sequential(
            SQIConvBlock(in_channels=12,  out_channels=32,  kernel_size=7),
            SQIConvBlock(in_channels=32,  out_channels=64,  kernel_size=7),
            SQIConvBlock(in_channels=64,  out_channels=128, kernel_size=7),
        )

        # GlobalAvgPool — average across the 400 time steps
        # output: (batch, 128)
        self.global_avg_pool = nn.AdaptiveAvgPool1d(output_size=1)

        self.classifier = nn.Sequential(
            nn.Flatten(),                   # (batch, 128)
            nn.Linear(128, 32),
            nn.ReLU(inplace=True),
            nn.Dropout(p=0.3),
            nn.Linear(32, 1),
            nn.Sigmoid(),                   # output: 0.0 to 1.0
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        """
        Args:
            x: shape (batch, 12, 400)
        Returns:
            quality_score: shape (batch, 1)
        """
        x = self.encoder(x)               # (batch, 128, 400)
        x = self.global_avg_pool(x)        # (batch, 128, 1)
        x = self.classifier(x)             # (batch, 1)
        return x

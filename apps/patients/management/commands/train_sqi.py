# apps/patients/management/commands/train_sqi.py
"""
Management command: train_sqi
-------------------------------
Trains the SQI CNN model to classify beats as CLEAN or CORRUPTED.

What this command does:
  1. Loads beats from your existing .npy files (media/beats/)
  2. Auto-labels them using simple signal quality rules
     (no manual labelling needed — rules catch obvious corruption)
  3. Trains the SQICNN on those labelled beats
  4. Saves the trained weights to checkpoints/sqi_model.pth

Auto-labelling rules (no manual work needed):
  CORRUPTED if ANY of:
    - Flat line: std of any lead < 0.01  (electrode fell off)
    - Clipping:  max or min hits ±10     (ADC limit hit)
    - Extreme spike: any sample > 20 std from mean  (motion burst)
    - NaN or Inf present in signal
  CLEAN otherwise.

Usage:
    python manage.py train_sqi
    python manage.py train_sqi --max-records 500   # use fewer records (faster test)
    python manage.py train_sqi --epochs 20
    python manage.py train_sqi --threshold 0.6     # adjust decision boundary
"""

import os
import numpy as np
import torch
import torch.nn as nn
from torch.utils.data import Dataset, DataLoader, random_split
from django.conf import settings
from django.core.management.base import BaseCommand

from apps.patients.models import ProcessedECGRecord
from apps.patients.ml_models.sqi_cnn import SQICNN


# ─── Auto-labelling rules ─────────────────────────────────────────────────────

def _auto_label_beat(beat: np.ndarray) -> int:
    """
    Automatically classify one beat as clean (1) or corrupted (0).

    Args:
        beat: shape (num_leads, 400)

    Returns:
        1 = clean
        0 = corrupted
    """
    # Rule 1: NaN or Inf present
    if not np.isfinite(beat).all():
        return 0

    # Rule 2: flat line — any lead has near-zero variance
    per_lead_std = np.std(beat, axis=1)   # shape (num_leads,)
    if np.any(per_lead_std < 0.01):
        return 0

    # Rule 3: clipping — signal hit ADC ceiling or floor
    if np.any(np.abs(beat) > 10.0):
        return 0

    # Rule 4: extreme spike — any sample is >20 std from the lead mean
    lead_means = np.mean(beat, axis=1, keepdims=True)   # (num_leads, 1)
    lead_stds  = np.std(beat,  axis=1, keepdims=True)   # (num_leads, 1)
    lead_stds[lead_stds < 1e-8] = 1.0
    z_scores = np.abs((beat - lead_means) / lead_stds)
    if np.any(z_scores > 20.0):
        return 0

    return 1


# ─── Dataset ──────────────────────────────────────────────────────────────────

class BeatQualityDataset(Dataset):
    """
    Loads beats from .npy files, auto-labels them, returns (tensor, label) pairs.
    """

    def __init__(self, beats: np.ndarray, labels: np.ndarray):
        self.beats  = torch.tensor(beats,  dtype=torch.float32)   # (N, leads, 400)
        self.labels = torch.tensor(labels, dtype=torch.float32)   # (N,)

    def __len__(self) -> int:
        return len(self.beats)

    def __getitem__(self, idx: int):
        return self.beats[idx], self.labels[idx]


# ─── Command ──────────────────────────────────────────────────────────────────

class Command(BaseCommand):
    help = "Train the SQI CNN model to classify ECG beats as clean or corrupted."

    def add_arguments(self, parser):
        parser.add_argument(
            "--max-records",
            type=int,
            default=2000,
            help="Max number of ProcessedECGRecords to load beats from (default: 2000).",
        )
        parser.add_argument(
            "--epochs",
            type=int,
            default=15,
            help="Number of training epochs (default: 15).",
        )
        parser.add_argument(
            "--batch-size",
            type=int,
            default=64,
            help="Batch size for training (default: 64).",
        )
        parser.add_argument(
            "--lr",
            type=float,
            default=1e-3,
            help="Learning rate (default: 0.001).",
        )
        parser.add_argument(
            "--val-split",
            type=float,
            default=0.15,
            help="Fraction of data to use for validation (default: 0.15).",
        )

    # ─────────────────────────────────────────────────────────────────────────
    def handle(self, *args, **options):
        max_records = options["max_records"]
        epochs      = options["epochs"]
        batch_size  = options["batch_size"]
        lr          = options["lr"]
        val_split   = options["val_split"]

        # ── Ensure checkpoints dir exists ─────────────────────────────────────
        checkpoint_dir = os.path.join(settings.BASE_DIR, "checkpoints")
        os.makedirs(checkpoint_dir, exist_ok=True)
        checkpoint_path = os.path.join(checkpoint_dir, "sqi_model.pth")

        # ── Load beats from .npy files ────────────────────────────────────────
        self.stdout.write("Loading beats from ProcessedECGRecords ...")

        records = (
            ProcessedECGRecord.objects
            .filter(status="done")
            .exclude(beats_file_path__isnull=True)
            .order_by("?")          # random order so we sample all datasets
            [:max_records]
        )

        all_beats  = []
        all_labels = []
        loaded     = 0
        skipped    = 0

        for proc in records:
            if not os.path.exists(proc.beats_file_path):
                skipped += 1
                continue

            try:
                beats = np.load(proc.beats_file_path)   # shape (N, num_leads, 400)
            except Exception:
                skipped += 1
                continue

            # Ensure shape is (N, 12, 400) — skip malformed files
            if beats.ndim != 3 or beats.shape[2] != 400:
                skipped += 1
                continue

            # Pad or trim leads to 12 if needed
            if beats.shape[1] != 12:
                skipped += 1
                continue

            for beat in beats:
                label = _auto_label_beat(beat)
                all_beats.append(beat)
                all_labels.append(label)

            loaded += 1

        if len(all_beats) == 0:
            self.stderr.write(self.style.ERROR(
                "No beats found. Run preprocess_all first."
            ))
            return

        beats_arr  = np.stack(all_beats,  axis=0).astype(np.float32)
        labels_arr = np.array(all_labels, dtype=np.float32)

        n_clean     = int(labels_arr.sum())
        n_corrupted = len(labels_arr) - n_clean

        self.stdout.write(
            f"Loaded {len(beats_arr)} beats from {loaded} records "
            f"(skipped {skipped} records).\n"
            f"  Clean     : {n_clean}\n"
            f"  Corrupted : {n_corrupted}\n"
        )

        if n_corrupted == 0:
            self.stdout.write(self.style.WARNING(
                "No corrupted beats found — all beats passed quality rules.\n"
                "This is expected for very clean datasets.\n"
                "The model will still train and learn to score beats."
            ))

        # ── Build dataset and split ───────────────────────────────────────────
        dataset  = BeatQualityDataset(beats_arr, labels_arr)
        n_val    = max(1, int(len(dataset) * val_split))
        n_train  = len(dataset) - n_val
        train_ds, val_ds = random_split(dataset, [n_train, n_val])

        train_loader = DataLoader(train_ds, batch_size=batch_size, shuffle=True)
        val_loader   = DataLoader(val_ds,   batch_size=batch_size, shuffle=False)

        # ── Build model + loss + optimizer ────────────────────────────────────
        device = torch.device("cpu")
        model  = SQICNN().to(device)

        # Weighted loss — if dataset is imbalanced (more clean than corrupted)
        if n_corrupted > 0:
            pos_weight = torch.tensor([n_corrupted / n_clean], dtype=torch.float32)
        else:
            pos_weight = torch.tensor([1.0], dtype=torch.float32)

        criterion = nn.BCEWithLogitsLoss(pos_weight=pos_weight)
        optimizer = torch.optim.Adam(model.parameters(), lr=lr)
        scheduler = torch.optim.lr_scheduler.StepLR(optimizer, step_size=5, gamma=0.5)

        self.stdout.write(f"\nTraining for {epochs} epochs ...\n")

        # ── Training loop ─────────────────────────────────────────────────────
        best_val_loss = float("inf")

        for epoch in range(1, epochs + 1):
            # Train
            model.train()
            train_loss = 0.0
            for beats_batch, labels_batch in train_loader:
                beats_batch  = beats_batch.to(device)
                labels_batch = labels_batch.to(device).unsqueeze(1)

                optimizer.zero_grad()

                # Use raw logits for BCEWithLogitsLoss (more stable than BCE)
                # Temporarily bypass Sigmoid in classifier
                logits = self._forward_logits(model, beats_batch)
                loss   = criterion(logits, labels_batch)

                loss.backward()
                optimizer.step()
                train_loss += loss.item()

            scheduler.step()
            avg_train = train_loss / len(train_loader)

            # Validate
            model.eval()
            val_loss   = 0.0
            correct    = 0
            total      = 0

            with torch.no_grad():
                for beats_batch, labels_batch in val_loader:
                    beats_batch  = beats_batch.to(device)
                    labels_batch = labels_batch.to(device).unsqueeze(1)

                    logits = self._forward_logits(model, beats_batch)
                    loss   = criterion(logits, labels_batch)
                    val_loss += loss.item()

                    preds   = (torch.sigmoid(logits) >= 0.5).float()
                    correct += (preds == labels_batch).sum().item()
                    total   += labels_batch.size(0)

            avg_val  = val_loss / len(val_loader)
            accuracy = correct / total * 100

            self.stdout.write(
                f"  Epoch {epoch:>2}/{epochs}  "
                f"train_loss={avg_train:.4f}  "
                f"val_loss={avg_val:.4f}  "
                f"val_acc={accuracy:.1f}%"
            )

            # Save best model
            if avg_val < best_val_loss:
                best_val_loss = avg_val
                torch.save(model.state_dict(), checkpoint_path)

        # ── Done ──────────────────────────────────────────────────────────────
        self.stdout.write(self.style.SUCCESS(
            f"\nTraining complete!\n"
            f"  Best val loss : {best_val_loss:.4f}\n"
            f"  Saved to      : {checkpoint_path}\n"
        ))
        self.stdout.write(
            "Next: run  python manage.py run_sqi_gate  to apply to all records."
        )

    @staticmethod
    def _forward_logits(model: SQICNN, x: torch.Tensor) -> torch.Tensor:
        """
        Run forward pass but return logits (before Sigmoid) for BCEWithLogitsLoss.
        BCEWithLogitsLoss is numerically more stable than BCE(Sigmoid(x)).
        """
        x = model.encoder(x)
        x = model.global_avg_pool(x)
        x = torch.flatten(x, 1)
        # classifier: Linear → ReLU → Dropout → Linear (stop before Sigmoid)
        x = model.classifier[0](x)   # Flatten (already done)
        x = model.classifier[1](x)   # Linear 128→32
        x = model.classifier[2](x)   # ReLU
        x = model.classifier[3](x)   # Dropout
        x = model.classifier[4](x)   # Linear 32→1  ← logits, no Sigmoid
        return x

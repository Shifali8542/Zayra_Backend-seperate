# apps/patients/management/commands/run_sqi_gate.py
"""
Management command: run_sqi_gate
----------------------------------
Applies the trained SQI model to all ProcessedECGRecords and
saves a filtered .npy file containing only CLEAN beats.

What it does per record:
  1. Loads beats from beats_file_path (.npy)
  2. Runs each beat through SQIGate
  3. Saves clean beats to media/beats_clean/<filename>.npy
  4. Updates ProcessedECGRecord:
       sqi_beats_file_path = path to clean .npy
       sqi_num_clean       = count of clean beats
       sqi_num_corrupted   = count of discarded beats
       sqi_applied         = True

Requires: checkpoints/sqi_model.pth (run train_sqi first)

Usage:
    python manage.py run_sqi_gate
    python manage.py run_sqi_gate --dataset cpsc_2018
    python manage.py run_sqi_gate --limit 100
    python manage.py run_sqi_gate --reset   (re-run even if already done)
"""

import os
import numpy as np
from django.conf import settings
from django.core.management.base import BaseCommand

from apps.patients.models import ProcessedECGRecord
from apps.patients.utils.sqi_gate import SQIGate


VALID_DATASETS = ["ptb_diagnostic", "ptb_xl", "cpsc_2018", "georgia_12lead"]


class Command(BaseCommand):
    help = "Apply trained SQI gate to all ProcessedECGRecords — keeps only clean beats."

    def add_arguments(self, parser):
        parser.add_argument(
            "--dataset",
            type=str,
            default=None,
            choices=VALID_DATASETS,
            help="Only process records from this dataset (default: all datasets).",
        )
        parser.add_argument(
            "--limit",
            type=int,
            default=None,
            help="Only process the first N records (for testing).",
        )
        parser.add_argument(
            "--reset",
            action="store_true",
            help="Re-run even records already marked as sqi_applied=True.",
        )

    # ─────────────────────────────────────────────────────────────────────────
    def handle(self, *args, **options):
        dataset = options["dataset"]
        limit   = options["limit"]
        reset   = options["reset"]

        # ── Ensure output directory ───────────────────────────────────────────
        clean_dir = os.path.join(settings.MEDIA_ROOT, "beats_clean")
        os.makedirs(clean_dir, exist_ok=True)

        # ── Fetch records ─────────────────────────────────────────────────────
        qs = ProcessedECGRecord.objects.filter(
            status="done"
        ).exclude(beats_file_path__isnull=True).select_related(
            "ecg_record__patient"
        )

        if dataset:
            qs = qs.filter(ecg_record__patient__dataset_source=dataset)

        if not reset:
            qs = qs.filter(sqi_applied=False)

        if limit:
            qs = qs[:limit]

        total = qs.count()

        if total == 0:
            self.stdout.write(self.style.WARNING(
                "No records to process.\n"
                "  → Use --reset to reprocess already-completed records."
            ))
            return

        self.stdout.write(f"Applying SQI gate to {total} records ...\n")

        # ── Load gate once — model stays in memory for all records ───────────
        gate = SQIGate()

        done            = 0
        failed          = 0
        total_clean     = 0
        total_corrupted = 0

        # ── Main loop ─────────────────────────────────────────────────────────
        for idx, proc in enumerate(qs.iterator(), 1):

            if idx % 200 == 0 or idx == total:
                self.stdout.write(
                    f"  [{idx}/{total}]  done={done}  failed={failed}  "
                    f"clean={total_clean}  corrupted={total_corrupted}"
                )

            if not os.path.exists(proc.beats_file_path):
                failed += 1
                continue

            try:
                beats = np.load(proc.beats_file_path)   # (N, 12, 400)
            except Exception:
                failed += 1
                continue

            if beats.ndim != 3 or beats.shape[2] != 400:
                failed += 1
                continue

            # ── Run SQI gate ──────────────────────────────────────────────────
            clean_beats, clean_idx, corrupted_idx = gate.filter_beats(beats)

            n_clean     = len(clean_idx)
            n_corrupted = len(corrupted_idx)
            total_clean     += n_clean
            total_corrupted += n_corrupted

            # ── Save clean beats ──────────────────────────────────────────────
            npy_filename = os.path.basename(proc.beats_file_path).replace(
                ".npy", "_clean.npy"
            )
            clean_path = os.path.join(clean_dir, npy_filename)

            if n_clean > 0:
                np.save(clean_path, clean_beats)
            else:
                # No clean beats — save empty array so path still points somewhere
                np.save(clean_path, np.empty((0, 12, 400), dtype=np.float32))

            # ── Update DB ─────────────────────────────────────────────────────
            proc.sqi_beats_file_path = clean_path
            proc.sqi_num_clean       = n_clean
            proc.sqi_num_corrupted   = n_corrupted
            proc.sqi_applied         = True
            proc.save(update_fields=[
                "sqi_beats_file_path",
                "sqi_num_clean",
                "sqi_num_corrupted",
                "sqi_applied",
            ])

            done += 1

        # ── Summary ───────────────────────────────────────────────────────────
        self.stdout.write("\n" + "─" * 50)
        self.stdout.write(self.style.SUCCESS(
            f"SQI gate complete!\n"
            f"  Records processed : {done}\n"
            f"  Failed            : {failed}\n"
            f"  Clean beats kept  : {total_clean}\n"
            f"  Corrupted removed : {total_corrupted}\n"
        ))
        if (total_clean + total_corrupted) > 0:
            pct = total_corrupted / (total_clean + total_corrupted) * 100
            self.stdout.write(f"  Corruption rate   : {pct:.1f}%\n")

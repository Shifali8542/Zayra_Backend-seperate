"""
Management command: preprocess_all
------------------------------------
Bulk-runs Step 4 preprocessing pipeline for all ECGRecords
belonging to a given dataset.

Usage:
    python manage.py preprocess_all --dataset cpsc_2018
    python manage.py preprocess_all --dataset georgia_12lead
    python manage.py preprocess_all --dataset ptb_diagnostic
    python manage.py preprocess_all --dataset ptb_xl
    python manage.py preprocess_all --dataset cpsc_2018 --limit 50
    python manage.py preprocess_all --dataset cpsc_2018 --reset

What it does per record:
    1. Calls run_preprocessing_pipeline() from preprocessing_pipeline.py
    2. Saves beats as .npy file to media/beats/
    3. Creates/updates ProcessedECGRecord in DB
"""

import os
import numpy as np
from django.conf import settings
from django.core.management.base import BaseCommand

from apps.patients.models import ECGRecord, ProcessedECGRecord
from apps.patients.utils.preprocessing_pipeline import run_preprocessing_pipeline


VALID_DATASETS = ["ptb_diagnostic", "ptb_xl", "cpsc_2018", "georgia_12lead"]


class Command(BaseCommand):
    help = "Bulk-preprocess all ECGRecords for a given dataset (Step 4)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--dataset",
            type=str,
            required=True,
            choices=VALID_DATASETS,
            help="Which dataset to preprocess.",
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
            help="Re-process even records already marked as done.",
        )

    # ─────────────────────────────────────────────────────────────────────────
    def handle(self, *args, **options):
        dataset  = options["dataset"]
        limit    = options["limit"]
        reset    = options["reset"]

        # ── Ensure beats directory exists ─────────────────────────────────────
        beats_dir = os.path.join(settings.MEDIA_ROOT, "beats")
        os.makedirs(beats_dir, exist_ok=True)

        # ── Fetch records ─────────────────────────────────────────────────────
        qs = ECGRecord.objects.filter(
            patient__dataset_source=dataset
        ).select_related("patient")

        if not reset:
            # Skip records already successfully processed
            already_done = ProcessedECGRecord.objects.filter(
                status="done"
            ).values_list("ecg_record_id", flat=True)
            qs = qs.exclude(id__in=already_done)

        if limit:
            qs = qs[:limit]

        total = qs.count()

        if total == 0:
            self.stdout.write(self.style.WARNING(
                f"No records to process for dataset '{dataset}'.\n"
                f"  → If all are already done, use --reset to reprocess."
            ))
            return

        self.stdout.write(f"Processing {total} records for dataset: {dataset}\n")

        done    = 0
        failed  = 0
        skipped = 0

        # ── Main loop ─────────────────────────────────────────────────────────
        for idx, ecg_record in enumerate(qs.iterator(), 1):

            # Progress log every 100 records
            if idx % 100 == 0 or idx == total:
                self.stdout.write(
                    f"  [{idx}/{total}]  done={done}  failed={failed}  skipped={skipped}"
                )

            # ── Get or create ProcessedECGRecord row ──────────────────────────
            proc, _ = ProcessedECGRecord.objects.get_or_create(
                ecg_record=ecg_record
            )
            proc.status = "processing"
            proc.save(update_fields=["status"])

            # ── Run pipeline ──────────────────────────────────────────────────
            result = run_preprocessing_pipeline(ecg_record.file_path)

            if result["error"]:
                proc.status        = "failed"
                proc.error_message = result["error"]
                proc.save(update_fields=["status", "error_message"])
                failed += 1
                self.stderr.write(
                    f"  FAILED {ecg_record.record_name}: {result['error']}"
                )
                continue

            # ── Save .npy beat file ───────────────────────────────────────────
            npy_filename = f"patient_{ecg_record.patient_id}_record_{ecg_record.id}.npy"
            npy_path     = os.path.join(beats_dir, npy_filename)
            np.save(npy_path, result["beats"])

            # ── Update ProcessedECGRecord ─────────────────────────────────────
            proc.status          = "done"
            proc.beats_file_path = npy_path
            proc.num_beats       = result["num_beats"]
            proc.num_leads       = result["num_leads"]
            proc.beat_length     = result["beat_length"]
            proc.sampling_rate   = result["sampling_rate"]
            proc.original_fs     = result["original_fs"]
            proc.norm_mean       = result["norm_mean"]
            proc.norm_std        = result["norm_std"]
            proc.error_message   = None
            proc.save()

            done += 1

        # ── Final summary ─────────────────────────────────────────────────────
        self.stdout.write("\n" + "─" * 50)
        self.stdout.write(self.style.SUCCESS(
            f"Preprocessing complete for '{dataset}':\n"
            f"  Done    : {done}\n"
            f"  Failed  : {failed}\n"
            f"  Skipped : {skipped}\n"
        ))

        if failed > 0:
            self.stdout.write(self.style.WARNING(
                f"  {failed} records failed — check error_message in DB:\n"
                f"  python manage.py shell\n"
                f"  >>> from apps.patients.models import ProcessedECGRecord\n"
                f"  >>> ProcessedECGRecord.objects.filter(status='failed').values('ecg_record__record_name', 'error_message')"
            ))
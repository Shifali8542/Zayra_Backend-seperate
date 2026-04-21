"""
Management command: assign_splits
----------------------------------
Assigns train / validation / test split to EVERY ECGRecord
using a strict patient-level split — no patient leakage.

Split ratio: 70% train | 15% validation | 15% test

Works for ALL 4 datasets:
    patient001  ... → PTB Diagnostic   (patient_code starts with "patient")
    ptbxl_00001 ... → PTB-XL           (patient_code starts with "ptbxl_")
    cpsc_A0001  ... → CPSC 2018        (patient_code starts with "cpsc_")
    georgia_A0001.. → Georgia 12-Lead  (patient_code starts with "georgia_")

Also updates Patient.dataset_source field for all patients.

Usage:
    python manage.py assign_splits
    python manage.py assign_splits --reset   # clears all splits and reassigns
    python manage.py assign_splits --dry-run # shows stats without saving
"""

import random
from django.core.management.base import BaseCommand
from apps.patients.models import Patient, ECGRecord

TRAIN_RATIO = 0.70
VAL_RATIO   = 0.15
# TEST_RATIO  = 0.15  (remainder)

SEED = 42   # fixed seed → reproducible split every time

# Map patient_code prefix → dataset_source value
PREFIX_TO_SOURCE = {
    "patient":  "ptb_diagnostic",
    "ptbxl_":   "ptb_xl",
    "cpsc_":    "cpsc_2018",
    "georgia_": "georgia_12lead",
}


def _detect_source(patient_code: str) -> str:
    """Return the dataset_source string based on patient_code prefix."""
    for prefix, source in PREFIX_TO_SOURCE.items():
        if patient_code.startswith(prefix):
            return source
    return "unknown"


class Command(BaseCommand):
    help = (
        "Assign train/val/test splits to all ECGRecords (patient-level, no leakage). "
        "Works across all 4 datasets."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--reset",
            action="store_true",
            help="Clear all existing split assignments before re-running.",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Show what would happen without writing to the database.",
        )

    # ─────────────────────────────────────────────────────────────────────────
    def handle(self, *args, **options):
        reset   = options["reset"]
        dry_run = options["dry_run"]

        if dry_run:
            self.stdout.write(self.style.WARNING("DRY RUN — no changes will be saved.\n"))

        # ── Optional reset ────────────────────────────────────────────────────
        if reset and not dry_run:
            cleared = ECGRecord.objects.exclude(split=None).update(split=None)
            self.stdout.write(self.style.WARNING(f"Cleared splits on {cleared} records."))

        # ── Fix dataset_source on all patients (idempotent) ───────────────────
        if not dry_run:
            self._backfill_dataset_source()

        # ── Collect all patient IDs and shuffle with fixed seed ───────────────
        patient_ids = list(
            Patient.objects.values_list("id", flat=True).order_by("id")
        )
        rng = random.Random(SEED)
        rng.shuffle(patient_ids)

        n = len(patient_ids)
        n_train = int(n * TRAIN_RATIO)
        n_val   = int(n * VAL_RATIO)

        train_ids = set(patient_ids[:n_train])
        val_ids   = set(patient_ids[n_train : n_train + n_val])
        test_ids  = set(patient_ids[n_train + n_val :])

        if dry_run:
            self.stdout.write(
                f"Would assign:\n"
                f"  Train : {len(train_ids)} patients\n"
                f"  Val   : {len(val_ids)} patients\n"
                f"  Test  : {len(test_ids)} patients\n"
                f"  Total : {n} patients"
            )
            self._print_class_stats(train_ids, val_ids, test_ids)
            return

        # ── Bulk-update ECGRecords by patient bucket ──────────────────────────
        ECGRecord.objects.filter(patient_id__in=train_ids).update(split="train")
        ECGRecord.objects.filter(patient_id__in=val_ids).update(split="validation")
        ECGRecord.objects.filter(patient_id__in=test_ids).update(split="test")

        # ── Summary ───────────────────────────────────────────────────────────
        self.stdout.write("\n" + "─" * 50)
        self.stdout.write(self.style.SUCCESS("Split assignment complete!"))
        self.stdout.write(
            f"  Train patients : {len(train_ids)}\n"
            f"  Val patients   : {len(val_ids)}\n"
            f"  Test patients  : {len(test_ids)}\n"
            f"  Total patients : {n}\n"
        )

        # Record counts
        t = ECGRecord.objects.filter(split="train").count()
        v = ECGRecord.objects.filter(split="validation").count()
        te = ECGRecord.objects.filter(split="test").count()
        self.stdout.write(
            f"  Train records  : {t}\n"
            f"  Val records    : {v}\n"
            f"  Test records   : {te}\n"
        )

        self._print_class_stats(train_ids, val_ids, test_ids)

    # ─── Helpers ──────────────────────────────────────────────────────────────

    def _backfill_dataset_source(self):
        """Set dataset_source on every Patient that doesn't have it yet."""
        needs_update = Patient.objects.filter(dataset_source__isnull=True)
        updated = 0
        for patient in needs_update:
            src = _detect_source(patient.patient_code)
            patient.dataset_source = src
            patient.save(update_fields=["dataset_source"])
            updated += 1
        if updated:
            self.stdout.write(f"  Backfilled dataset_source on {updated} patients.")

    def _print_class_stats(self, train_ids, val_ids, test_ids):
        """Print diagnosis_class distribution per split — useful for QA."""
        from django.db.models import Count
        self.stdout.write("\nDiagnosis class distribution:")
        self.stdout.write(f"  {'Class':<10}  {'Train':>7}  {'Val':>7}  {'Test':>7}")
        self.stdout.write("  " + "-" * 35)

        for cls in ["normal", "mi", "mimic", "other", None]:
            t = Patient.objects.filter(id__in=train_ids, diagnosis_class=cls).count()
            v = Patient.objects.filter(id__in=val_ids,   diagnosis_class=cls).count()
            te = Patient.objects.filter(id__in=test_ids,  diagnosis_class=cls).count()
            label = cls if cls else "unassigned"
            self.stdout.write(f"  {label:<10}  {t:>7}  {v:>7}  {te:>7}")

"""
Management command: assign_splits
----------------------------------
Assigns train/validation/test split to every ECGRecord
using a strict patient-level split (no patient leakage).

Split ratio: 70% train | 15% validation | 15% test
Also maps raw diagnosis text → 4 standard classes on Patient.

Usage:
    python manage.py assign_splits
    python manage.py assign_splits --dry-run
"""

import random
from django.core.management.base import BaseCommand
from apps.patients.models import Patient, ECGRecord


# ─── Diagnosis → Class Mapping ───────────────────────────────
# Maps keywords found in raw diagnosis text to one of 4 classes.
# Order matters: MI check comes before Others.

MIMIC_KEYWORDS = [
    "lbbb", "left bundle branch block",
    "lvh", "left ventricular hypertrophy",
    "pericarditis",
    "brugada",
    "rbbb", "right bundle branch block",
    "rvh", "right ventricular hypertrophy",
]

MI_KEYWORDS = [
    "myocardial infarction", "infarction", "mi",
    "ischemia", "ischaemia",
    "stemi", "nstemi",
    "anterior infarct", "inferior infarct", "lateral infarct",
]

NORMAL_KEYWORDS = [
    "normal", "healthy", "no significant",
]

OTHER_KEYWORDS = [
    "atrial fibrillation", "af", "svt",
    "supraventricular", "arrhythmia",
    "flutter", "tachycardia", "bradycardia",
]


def map_diagnosis_to_class(diagnosis_text: str) -> str:
    """
    Maps raw diagnosis text → one of: normal | mi | mimic | other
    Priority order: mimic → mi → normal → other
    """
    if not diagnosis_text:
        return "other"

    text = diagnosis_text.lower()

    # Check Mimic FIRST — these look like MI but are NOT
    for keyword in MIMIC_KEYWORDS:
        if keyword in text:
            return "mimic"

    # Check MI
    for keyword in MI_KEYWORDS:
        if keyword in text:
            return "mi"

    # Check Normal
    for keyword in NORMAL_KEYWORDS:
        if keyword in text:
            return "normal"

    # Everything else
    return "other"


class Command(BaseCommand):
    help = "Assign train/validation/test splits to ECGRecord (patient-level, stratified)"

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Preview split counts without writing to database",
        )
        parser.add_argument(
            "--seed",
            type=int,
            default=42,
            help="Random seed for reproducibility (default: 42)",
        )

    def handle(self, *args, **options):
        dry_run = options["dry_run"]
        seed = options["seed"]
        random.seed(seed)

        self.stdout.write(self.style.NOTICE("=== Step 3: Assign Splits ===\n"))

        # ── 1. Map diagnosis_class on every Patient ──────────
        self.stdout.write("Mapping diagnosis → class for all patients...")
        patients = list(Patient.objects.all())
        class_counts = {"normal": 0, "mi": 0, "mimic": 0, "other": 0}

        for patient in patients:
            cls = map_diagnosis_to_class(patient.diagnosis)
            patient.diagnosis_class = cls
            class_counts[cls] += 1

        if not dry_run:
            Patient.objects.bulk_update(patients, ["diagnosis_class"])
            self.stdout.write(self.style.SUCCESS("  ✓ diagnosis_class updated for all patients"))
        else:
            self.stdout.write("  [DRY RUN] Would update diagnosis_class")

        self.stdout.write(f"  Class distribution: {class_counts}\n")

        # ── 2. Group patients by diagnosis_class ─────────────
        # Stratified = each class gets its own 70/15/15 split
        # This ensures MI patients are spread across all 3 buckets
        groups = {"normal": [], "mi": [], "mimic": [], "other": []}
        for patient in patients:
            groups[patient.diagnosis_class].append(patient.id)

        # ── 3. Split each group 70/15/15 ─────────────────────
        train_ids, val_ids, test_ids = [], [], []

        for cls, patient_ids in groups.items():
            random.shuffle(patient_ids)
            n = len(patient_ids)
            n_train = int(n * 0.70)
            n_val = int(n * 0.15)

            train_ids += patient_ids[:n_train]
            val_ids += patient_ids[n_train:n_train + n_val]
            test_ids += patient_ids[n_train + n_val:]

            self.stdout.write(
                f"  {cls.upper()}: {n} patients → "
                f"train={len(patient_ids[:n_train])} | "
                f"val={len(patient_ids[n_train:n_train+n_val])} | "
                f"test={len(patient_ids[n_train+n_val:])}"
            )

        # ── 4. Assign split to ALL ECGRecords of each patient ─
        # Critical rule: ALL records of one patient → same bucket
        self.stdout.write("\nAssigning split to ECGRecords...")

        if not dry_run:
            ECGRecord.objects.filter(patient_id__in=train_ids).update(split="train")
            ECGRecord.objects.filter(patient_id__in=val_ids).update(split="validation")
            ECGRecord.objects.filter(patient_id__in=test_ids).update(split="test")

        # ── 5. Summary ────────────────────────────────────────
        total = ECGRecord.objects.count()
        train_count = ECGRecord.objects.filter(split="train").count()
        val_count = ECGRecord.objects.filter(split="validation").count()
        test_count = ECGRecord.objects.filter(split="test").count()
        unassigned = ECGRecord.objects.filter(split__isnull=True).count()

        self.stdout.write(self.style.SUCCESS("\n=== Final Split Summary ==="))
        self.stdout.write(f"  Total ECGRecords : {total}")
        self.stdout.write(f"  Train            : {train_count} ({round(train_count/total*100)}%)")
        self.stdout.write(f"  Validation       : {val_count} ({round(val_count/total*100)}%)")
        self.stdout.write(f"  Test             : {test_count} ({round(test_count/total*100)}%)")
        self.stdout.write(f"  Unassigned       : {unassigned}")

        if dry_run:
            self.stdout.write(self.style.WARNING("\n[DRY RUN] No changes written to database."))
        else:
            self.stdout.write(self.style.SUCCESS("\n✓ Step 3 complete — splits assigned!"))
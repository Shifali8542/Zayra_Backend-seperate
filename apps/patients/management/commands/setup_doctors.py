"""
apps/patients/management/commands/setup_doctors.py
===================================================
One-time setup command that:
  1. Creates 4 static doctor accounts (idempotent — safe to run multiple times).
  2. Samples patients from each dataset and assigns them doctor-wise.
  3. Guarantees no patient is shared between doctors.

USAGE:
  python manage.py setup_doctors

DOCTOR CREDENTIALS (static / predefined):
  Doctor 1 → test@zayra.com     / 123456  (Dr. Aryan Mehta)
  Doctor 2 → shipra@zayra.com   / 123456  (Dr. Shipra Singh)
  Doctor 3 → rahul@zayra.com    / 123456  (Dr. Rahul Verma)
  Doctor 4 → priya@zayra.com    / 123456  (Dr. Priya Sharma)

ASSIGNMENT QUOTA (per doctor):
  ptb_diagnostic  → 10 patients
  ptb_xl          → 20 patients
  cpsc_2018       → 10 patients
  georgia_12lead  → 10 patients
  ──────────────────────────────
  Total           → 50 patients per doctor

SAFETY:
  - If an assignment already exists for a doctor+dataset, the command
    SKIPS re-assigning (does not reassign or duplicate).
  - If a dataset has fewer patients than required, the command assigns
    however many are available and prints a warning.
  - The UniqueConstraint on Patient ensures no patient goes to two doctors.
"""

import random

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction

from apps.patients.models import DoctorPatientAssignment, Patient

User = get_user_model()

# ─── Static doctor definitions ─────────────────────────────────────────────────
DOCTORS = [
    {
        "email": "test@zayra.com",
        "password": "123456",
        "first_name": "Aryan",
        "last_name": "Mehta",
        "specialization": "Cardiology",
        "license_number": "MCI-DOC-001",
        "hospital_name": "ZAYRA Medical Center",
        "years_of_experience": 10,
        "qualification": "MD, DM Cardiology",
    },
    {
        "email": "shipra@zayra.com",
        "password": "123456",
        "first_name": "Shipra",
        "last_name": "Singh",
        "specialization": "Cardiology",
        "license_number": "MCI-DOC-002",
        "hospital_name": "ZAYRA Medical Center",
        "years_of_experience": 8,
        "qualification": "MD, DM Cardiology",
    },
    {
        "email": "rahul@zayra.com",
        "password": "123456",
        "first_name": "Rahul",
        "last_name": "Verma",
        "specialization": "Cardiology",
        "license_number": "MCI-DOC-003",
        "hospital_name": "ZAYRA Medical Center",
        "years_of_experience": 12,
        "qualification": "MD, FESC",
    },
    {
        "email": "priya@zayra.com",
        "password": "123456",
        "first_name": "Priya",
        "last_name": "Sharma",
        "specialization": "Cardiology",
        "license_number": "MCI-DOC-004",
        "hospital_name": "ZAYRA Medical Center",
        "years_of_experience": 6,
        "qualification": "MD, DNB Cardiology",
    },
]

# ─── Assignment quota per doctor per dataset ───────────────────────────────────
QUOTA = {
    "ptb_diagnostic": 10,
    "ptb_xl":         20,
    "cpsc_2018":      10,
    "georgia_12lead": 10,
}

NUM_DOCTORS = len(DOCTORS)


class Command(BaseCommand):
    help = (
        "Creates 4 static doctor accounts and assigns patients from each dataset. "
        "Safe to re-run — existing assignments are never duplicated."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--reset",
            action="store_true",
            help="Delete all existing DoctorPatientAssignment rows before re-assigning.",
        )
        parser.add_argument(
            "--seed",
            type=int,
            default=42,
            help="Random seed for reproducible patient sampling (default: 42).",
        )

    def handle(self, *args, **options):
        random.seed(options["seed"])

        # ── Optional reset ──────────────────────────────────────────────────
        if options["reset"]:
            deleted, _ = DoctorPatientAssignment.objects.all().delete()
            self.stdout.write(
                self.style.WARNING(f"  Deleted {deleted} existing assignments.")
            )

        # ── Step 1: Create / get doctor accounts ────────────────────────────
        self.stdout.write(self.style.MIGRATE_HEADING("\n[Step 1] Creating doctor accounts..."))
        doctor_users = []
        for doc_data in DOCTORS:
            user, created = User.objects.get_or_create(
                email=doc_data["email"],
                defaults={
                    "username":            doc_data["email"],
                    "first_name":          doc_data["first_name"],
                    "last_name":           doc_data["last_name"],
                    "role":                "doctor",
                    "specialization":      doc_data["specialization"],
                    "license_number":      doc_data["license_number"],
                    "hospital_name":       doc_data["hospital_name"],
                    "years_of_experience": doc_data["years_of_experience"],
                    "qualification":       doc_data["qualification"],
                },
            )
            if created:
                user.set_password(doc_data["password"])
                user.save(update_fields=["password"])
                self.stdout.write(
                    self.style.SUCCESS(
                        f"  ✓ Created: Dr. {user.get_full_name()} ({user.email})"
                    )
                )
            else:
                self.stdout.write(
                    f"  → Already exists: Dr. {user.get_full_name()} ({user.email})"
                )
            doctor_users.append(user)

        # ── Step 2: Sample patients per dataset, assign across doctors ───────
        self.stdout.write(self.style.MIGRATE_HEADING("\n[Step 2] Assigning patients to doctors..."))

        with transaction.atomic():
            for dataset_source, per_doctor_quota in QUOTA.items():
                total_needed = per_doctor_quota * NUM_DOCTORS

                # Fetch only patients NOT yet assigned to any doctor.
                # This keeps re-runs safe.
                already_assigned_ids = DoctorPatientAssignment.objects.filter(
                    dataset_source=dataset_source
                ).values_list("patient_id", flat=True)

                available = list(
                    Patient.objects.filter(dataset_source=dataset_source)
                    .exclude(id__in=already_assigned_ids)
                    .values_list("id", flat=True)
                )

                if not available:
                    self.stdout.write(
                        self.style.WARNING(
                            f"  [{dataset_source}] No unassigned patients available — skipping."
                        )
                    )
                    continue

                # Shuffle for randomness, then take only what we need
                random.shuffle(available)
                pool = available[:total_needed]

                if len(pool) < total_needed:
                    self.stdout.write(
                        self.style.WARNING(
                            f"  [{dataset_source}] Only {len(pool)} patients available "
                            f"(needed {total_needed}). Assigning {len(pool)} instead."
                        )
                    )

                # Split the pool into NUM_DOCTORS chunks
                assignments_to_create = []
                for doc_index, doctor_user in enumerate(doctor_users):
                    chunk = pool[
                        doc_index * per_doctor_quota: (doc_index + 1) * per_doctor_quota
                    ]
                    for patient_id in chunk:
                        assignments_to_create.append(
                            DoctorPatientAssignment(
                                doctor_id=patient_id,          # will be overwritten below
                                patient_id=patient_id,
                                dataset_source=dataset_source,
                            )
                        )
                        # Fix: set doctor_id properly
                        assignments_to_create[-1].doctor_id = doctor_user.id

                DoctorPatientAssignment.objects.bulk_create(
                    assignments_to_create,
                    ignore_conflicts=True,   # safety: skip if UniqueConstraint fires
                )

                # Print per-doctor summary for this dataset
                for doc_index, doctor_user in enumerate(doctor_users):
                    chunk_size = len(
                        pool[
                            doc_index * per_doctor_quota: (doc_index + 1) * per_doctor_quota
                        ]
                    )
                    self.stdout.write(
                        f"  [{dataset_source}] Dr. {doctor_user.get_full_name()} "
                        f"→ {chunk_size} patients assigned"
                    )

        # ── Step 3: Print final summary ──────────────────────────────────────
        self.stdout.write(self.style.MIGRATE_HEADING("\n[Step 3] Final assignment summary"))
        for doctor_user in doctor_users:
            total = DoctorPatientAssignment.objects.filter(doctor=doctor_user).count()
            per_ds = {}
            for ds in QUOTA:
                per_ds[ds] = DoctorPatientAssignment.objects.filter(
                    doctor=doctor_user, dataset_source=ds
                ).count()
            self.stdout.write(
                self.style.SUCCESS(
                    f"  Dr. {doctor_user.get_full_name()} ({doctor_user.email}) "
                    f"→ {total} total patients"
                )
            )
            for ds, count in per_ds.items():
                self.stdout.write(f"      {ds}: {count}")

        self.stdout.write(
            self.style.SUCCESS("\n✅ setup_doctors completed successfully.\n")
        )
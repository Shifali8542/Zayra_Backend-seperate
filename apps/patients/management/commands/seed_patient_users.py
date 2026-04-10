"""
Management command: seed_patient_users
Creates one User account per Patient in the PTB dataset.

Usage:
    python manage.py seed_patient_users           # create all
    python manage.py seed_patient_users --reset   # delete existing patient users first
    python manage.py seed_patient_users --dry-run # preview only

Credentials pattern:
    Email:    patient001@zayra.ai
    Password: zayra001   (5+ chars, digits only — easy to remember, easy to test)
"""

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

from apps.patients.models import Patient

User = get_user_model()


def _make_credentials(patient_code: str) -> tuple[str, str]:
    """
    Derive deterministic email + password from patient_code.
    patient_code examples: 'patient001', 'patient123'
    Returns: ('patient001@zayra.ai', 'zayra001')
    """
    # Extract numeric suffix: 'patient001' → '001'
    suffix = patient_code.replace("patient", "").strip()
    email = f"{patient_code}@zayra.ai"
    password = f"zayra{suffix}"          # e.g. 'zayra001' — always 8 chars, mixed
    return email, password


class Command(BaseCommand):
    help = "Seed one User account per Patient for dummy patient authentication."

    def add_arguments(self, parser):
        parser.add_argument(
            "--reset",
            action="store_true",
            help="Delete all existing patient-role users before seeding.",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Preview credentials without creating any users.",
        )

    def handle(self, *args, **options):
        reset = options["reset"]
        dry_run = options["dry_run"]

        if dry_run:
            self.stdout.write(self.style.WARNING("DRY RUN — no users will be created.\n"))

        # Optional: wipe existing patient users
        if reset and not dry_run:
            deleted_count, _ = User.objects.filter(role="patient").delete()
            self.stdout.write(self.style.WARNING(f"Deleted {deleted_count} existing patient users."))

        patients = Patient.objects.all().order_by("patient_code")
        created = 0
        skipped = 0

        for patient in patients:
            email, password = _make_credentials(patient.patient_code)

            if dry_run:
                self.stdout.write(f"  {patient.patient_code}  →  {email}  /  {password}")
                continue

            # Skip if user already exists and has this patient linked
            if User.objects.filter(email=email).exists():
                skipped += 1
                continue

            user = User.objects.create_user(
                username=email,          # username = email (avoids collision)
                email=email,
                password=password,
                first_name=patient.patient_code.capitalize(),
                last_name="",
                role="patient",          # must match your role field choices
                patient_profile=patient,
            )
            created += 1

        if not dry_run:
            self.stdout.write(self.style.SUCCESS(
                f"\nDone. Created: {created}  |  Skipped (already exist): {skipped}"
            ))
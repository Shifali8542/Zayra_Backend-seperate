"""
Management command: seed_ptbxl_users
Creates one User account per PTB-XL patient in the database.

Credentials pattern:
    Email:    ptbxl00302@zayra.ai
    Password: zayra00302

Usage:
    python manage.py seed_ptbxl_users              # create all
    python manage.py seed_ptbxl_users --dry-run    # preview only
    python manage.py seed_ptbxl_users --reset      # delete and recreate
"""

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from apps.patients.models import Patient

User = get_user_model()


def _make_credentials(patient_code: str) -> tuple[str, str]:
    """
    Derive email + password from ptbxl patient_code.
    'ptbxl_00302' → ('ptbxl00302@zayra.ai', 'zayra00302')
    """
    # Remove underscore for cleaner email: ptbxl_00302 → ptbxl00302
    clean = patient_code.replace("_", "")
    # Extract numeric suffix: ptbxl00302 → 00302
    suffix = clean.replace("ptbxl", "")
    email = f"{clean}@zayra.ai"
    password = f"zayra{suffix}"
    return email, password


class Command(BaseCommand):
    help = "Seed one User account per PTB-XL patient for dummy authentication."

    def add_arguments(self, parser):
        parser.add_argument(
            "--reset",
            action="store_true",
            help="Delete all existing ptbxl patient users before seeding.",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Preview credentials without creating any users.",
        )

    def handle(self, *args, **options):
        reset   = options["reset"]
        dry_run = options["dry_run"]

        if dry_run:
            self.stdout.write(self.style.WARNING("DRY RUN — no users will be created.\n"))

        # Only PTB-XL patients
        patients = Patient.objects.filter(
            patient_code__startswith="ptbxl_"
        ).order_by("patient_code")

        if not patients.exists():
            self.stderr.write(self.style.ERROR(
                "No PTB-XL patients found in DB.\n"
                "Run import first: python manage.py import_ptbxl <path>"
            ))
            return

        total = patients.count()
        self.stdout.write(f"Found {total} PTB-XL patients.\n")

        # Optional reset — only deletes ptbxl users, never touches patient001 users
        if reset and not dry_run:
            ptbxl_emails = [
                _make_credentials(p.patient_code)[0]
                for p in patients
            ]
            deleted, _ = User.objects.filter(
                email__in=ptbxl_emails
            ).delete()
            self.stdout.write(self.style.WARNING(
                f"Deleted {deleted} existing PTB-XL user accounts."
            ))

        created = 0
        skipped = 0
        failed = 0

        for patient in patients:
            email, password = _make_credentials(patient.patient_code)

            if dry_run:
                self.stdout.write(
                    f"  {patient.patient_code}  →  {email}  /  {password}"
                )
                continue

            # Skip if email already taken
            if User.objects.filter(email=email).exists():
                skipped += 1
                continue

            # Skip if this patient already has any user linked to it
            if User.objects.filter(patient_profile_id=patient.pk).exists():
                skipped += 1
                continue

            try:
                User.objects.create_user(
                    username=email,
                    email=email,
                    password=password,
                    first_name=patient.patient_code,
                    last_name="",
                    role="patient",
                    patient_profile=patient,
                )
                created += 1
            except Exception:
                # Patient profile already linked via a race or data inconsistency
                failed += 1

            # Progress update every 1000 patients
            if (created + skipped + failed) % 1000 == 0:
                self.stdout.write(
                    f"  Progress: {created + skipped + failed}/{total} "
                    f"(created={created}, skipped={skipped}, failed={failed})"
                )

        if not dry_run:
            self.stdout.write(self.style.SUCCESS(
                f"\nDone.\n"
                f"  Created : {created}\n"
                f"  Skipped : {skipped} (already exist)\n"
                f"  Failed  : {failed} (data conflicts — safe to ignore)\n"
            ))
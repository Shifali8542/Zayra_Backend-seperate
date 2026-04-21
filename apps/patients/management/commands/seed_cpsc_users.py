"""
Management command: seed_cpsc_users
Creates one User account per CPSC 2018 patient in the database.

Credentials pattern:
    Email:    cpscA0001@zayra.ai
    Password: zayraA0001

Usage:
    python manage.py seed_cpsc_users
    python manage.py seed_cpsc_users --dry-run
    python manage.py seed_cpsc_users --reset
"""

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from apps.patients.models import Patient

User = get_user_model()


def _make_credentials(patient_code: str) -> tuple[str, str]:
    """
    'cpsc_A0001' → ('cpscA0001@zayra.ai', 'zayraA0001')
    """
    clean = patient_code.replace("_", "")        # cpsc_A0001 → cpscA0001
    suffix = clean.replace("cpsc", "")           # cpscA0001  → A0001
    email = f"{clean}@zayra.ai"
    password = f"zayra{suffix}"
    return email, password


class Command(BaseCommand):
    help = "Seed one User account per CPSC 2018 patient for dummy authentication."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true",
            help="Delete all existing CPSC patient users before seeding.")
        parser.add_argument("--dry-run", action="store_true",
            help="Preview credentials without creating any users.")

    def handle(self, *args, **options):
        reset   = options["reset"]
        dry_run = options["dry_run"]

        if dry_run:
            self.stdout.write(self.style.WARNING("DRY RUN — no users will be created.\n"))

        patients = Patient.objects.filter(
            patient_code__startswith="cpsc_"
        ).order_by("patient_code")

        if not patients.exists():
            self.stderr.write(self.style.ERROR(
                "No CPSC patients found. Run: python manage.py import_cpsc <path>"
            ))
            return

        total = patients.count()
        self.stdout.write(f"Found {total} CPSC patients.\n")

        if reset and not dry_run:
            cpsc_emails = [_make_credentials(p.patient_code)[0] for p in patients]
            deleted, _ = User.objects.filter(email__in=cpsc_emails).delete()
            self.stdout.write(self.style.WARNING(
                f"Deleted {deleted} existing CPSC user accounts."
            ))

        created = 0
        skipped = 0
        failed  = 0

        for patient in patients:
            email, password = _make_credentials(patient.patient_code)

            if dry_run:
                self.stdout.write(f"  {patient.patient_code}  →  {email}  /  {password}")
                continue

            if User.objects.filter(email=email).exists():
                skipped += 1
                continue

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
                failed += 1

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
                f"  Failed  : {failed}\n"
            ))
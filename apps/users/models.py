"""
apps/users/models.py
====================
WHY THIS FILE EXISTS:
  This is the IDENTITY file. It defines WHO a person is in the ZAYRA system.
  Every person — doctor, patient, admin — starts here.

  Previously: patient fields, doctor fields, and auth were all mixed together.
  Now: users/ ONLY handles identity + role + auth credentials.
  Patient health data lives in apps/patients/models.py
  Doctor profile/actions live in apps/doctors/models.py

ROLE RULE:
  - role = "admin"   → can do everything
  - role = "doctor"  → can see all patients, run AI analysis
  - role = "nurse"   → limited patient access
  - role = "patient" → can only see their own data (via /me/ endpoints)

NO LOGIC CHANGE: All existing fields are kept exactly as they were.
Only separation of concern — nothing removed.
"""

from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    """
    Custom User model for ZAYRA platform.

    One table for all roles. Role field decides what the person can access.
    Doctor-specific fields (specialization, license_number etc.) are only
    used when role = "doctor" — blank for patients.
    Patient-specific fields (date_of_birth, gender etc.) only used when
    role = "patient" — blank for doctors.
    """

    phone = models.CharField(max_length=20, blank=True, null=True)

    role = models.CharField(
        max_length=20,
        choices=[
            ("admin", "Admin"),
            ("doctor", "Doctor"),
            ("nurse", "Nurse"),
            ("patient", "Patient"),
        ],
        default="patient",
    )

    # ─── Doctor-specific fields ──────────────────────────────────────────────
    # Only relevant when role = "doctor". Blank for patients.
    specialization = models.CharField(max_length=100, blank=True, null=True)
    license_number = models.CharField(max_length=50, blank=True, null=True)
    hospital_name = models.CharField(max_length=200, blank=True, null=True)
    years_of_experience = models.IntegerField(blank=True, null=True)
    qualification = models.CharField(max_length=100, blank=True, null=True)

    # ─── Patient-specific fields ─────────────────────────────────────────────
    # Only relevant when role = "patient". Blank for doctors.
    date_of_birth = models.DateField(blank=True, null=True)
    gender = models.CharField(max_length=10, blank=True, null=True)
    blood_group = models.CharField(max_length=5, blank=True, null=True)
    emergency_contact = models.CharField(max_length=20, blank=True, null=True)

    # ─── Link to patient health profile ─────────────────────────────────────
    # When a patient registers, their User account gets linked to a Patient
    # record (from ECG dataset). This is the bridge between auth and health data.
    # Doctors/admins have this as NULL.
    patient_profile = models.OneToOneField(
        "patients.Patient",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="user_account",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.get_full_name()} ({self.role})"

    # ─── Role helper properties ──────────────────────────────────────────────
    @property
    def is_doctor(self):
        return self.role in ("doctor", "admin")

    @property
    def is_patient(self):
        return self.role == "patient"

    @property
    def is_admin_user(self):
        return self.role == "admin"

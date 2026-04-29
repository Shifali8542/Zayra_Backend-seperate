"""
apps/patients/models.py

WHAT CHANGED (Doctor-Patient Assignment feature):
  - Added DoctorPatientAssignment model at the bottom of this file.
  - All existing models (Patient, ECGRecord, ProcessedECGRecord) are UNCHANGED.
  - No existing field, method, or Meta is modified.
"""

from django.db import models


class Patient(models.Model):
    """
    Patient from PTB Diagnostic / PTB-XL ECG Database.
    Stores demographic info and diagnosis from the dataset.
    patient_code is the unique ID from the dataset (e.g., "patient001", "HR00001").
    """

    DIAGNOSIS_CLASS_CHOICES = [
        ("normal", "Normal"),
        ("mi", "MI - Myocardial Infarction"),
        ("mimic", "Mimic Condition (LBBB/LVH/Pericarditis/Brugada)"),
        ("other", "Other Arrhythmia"),
    ]

    patient_code = models.CharField(max_length=20, unique=True, db_index=True)
    age = models.IntegerField(null=True, blank=True)
    sex = models.CharField(max_length=10, null=True, blank=True)
    diagnosis = models.TextField(null=True, blank=True)

    diagnosis_class = models.CharField(
        max_length=10,
        choices=DIAGNOSIS_CLASS_CHOICES,
        null=True,
        blank=True,
        db_index=True,
        help_text="Mapped class: normal / mi / mimic / other"
    )

    extra_info = models.JSONField(default=dict, blank=True)

    DATASET_SOURCE_CHOICES = [
        ("ptb_diagnostic",  "PTB Diagnostic"),
        ("ptb_xl",          "PTB-XL"),
        ("cpsc_2018",       "CPSC 2018"),
        ("georgia_12lead",  "Georgia 12-Lead"),
    ]

    dataset_source = models.CharField(
        max_length=20,
        choices=DATASET_SOURCE_CHOICES,
        null=True,
        blank=True,
        db_index=True,
        help_text="Which dataset this patient came from",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["patient_code"]

    def __str__(self):
        return f"{self.patient_code} - {self.diagnosis or 'No diagnosis'}"


class ECGRecord(models.Model):
    """
    Individual ECG recording session for a patient.
    One patient can have multiple ECG records.
    file_path points to the actual PTB/PTB-XL .dat/.hea files on disk.
    split = train/validation/test — used by AI training pipeline (Step 3).
    """

    SPLIT_CHOICES = [
        ("train", "Train"),
        ("validation", "Validation"),
        ("test", "Test"),
    ]

    patient = models.ForeignKey(
        Patient,
        on_delete=models.CASCADE,
        related_name="ecg_records"
    )
    record_name = models.CharField(max_length=50)
    file_path = models.CharField(max_length=500)
    sampling_rate = models.FloatField(null=True, blank=True)
    num_channels = models.IntegerField(null=True, blank=True)
    channel_names = models.JSONField(default=list, blank=True)
    num_samples = models.IntegerField(null=True, blank=True)
    duration_seconds = models.FloatField(null=True, blank=True)

    split = models.CharField(
        max_length=10,
        choices=SPLIT_CHOICES,
        null=True,
        blank=True,
        db_index=True,
        help_text="Dataset split: train (70%), validation (15%), test (15%)"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["record_name"]
        unique_together = ["patient", "record_name"]

    def __str__(self):
        return f"{self.patient.patient_code}/{self.record_name}"


class ProcessedECGRecord(models.Model):
    """
    Step 4 output — stores preprocessing results for one ECGRecord.
    beats_file_path stores the .npy file location on disk.
    """

    STATUS_CHOICES = [
        ("pending",    "Pending"),
        ("processing", "Processing"),
        ("done",       "Done"),
        ("failed",     "Failed"),
    ]

    ecg_record = models.OneToOneField(
        ECGRecord,
        on_delete=models.CASCADE,
        related_name="preprocessed",
    )
    status = models.CharField(
        max_length=12,
        choices=STATUS_CHOICES,
        default="pending",
        db_index=True,
    )
    beats_file_path = models.CharField(max_length=500, blank=True, null=True)
    num_beats  = models.IntegerField(null=True, blank=True)
    num_leads  = models.IntegerField(null=True, blank=True)
    beat_length = models.IntegerField(default=400)
    sampling_rate = models.IntegerField(default=500)
    norm_mean = models.JSONField(null=True, blank=True)
    norm_std  = models.JSONField(null=True, blank=True)
    original_fs = models.IntegerField(null=True, blank=True)

    # Step 5 SQI fields
    sqi_applied         = models.BooleanField(default=False, db_index=True)
    sqi_beats_file_path = models.CharField(max_length=500, blank=True, null=True)
    sqi_num_clean       = models.IntegerField(null=True, blank=True)
    sqi_num_corrupted   = models.IntegerField(null=True, blank=True)

    error_message = models.TextField(blank=True, null=True)
    processed_at  = models.DateTimeField(auto_now=True)
    created_at    = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Preprocessed [{self.status}] — {self.ecg_record}"


# ─── NEW: Doctor-Patient Assignment ───────────────────────────────────────────

class DoctorPatientAssignment(models.Model):
    """
    Maps each doctor to their assigned 50 patients (across 4 datasets).

    WHY THIS MODEL EXISTS:
      With ~40,000 patients in the DB, every doctor query was scanning all
      records. This table is the single source of truth for who sees what.
      Every patient-related API query now filters through this table —
      a doctor sees only their 50 rows, making all queries near-instant.

    ASSIGNMENT QUOTA (per doctor):
      PTB Diagnostic  →  10 patients
      PTB-XL          →  20 patients
      CPSC 2018       →  10 patients
      Georgia 12-Lead →  10 patients
      ─────────────────────────────
      Total           →  50 patients per doctor × 4 doctors = 200 rows total

    UNIQUENESS:
      The unique_together constraint ensures a patient can only be assigned
      to one doctor. No duplicates across doctors possible at the DB level.
    """

    doctor = models.ForeignKey(
        "users.User",
        on_delete=models.CASCADE,
        related_name="assigned_patients",
        limit_choices_to={"role": "doctor"},
        help_text="Doctor this assignment belongs to.",
    )
    patient = models.ForeignKey(
        Patient,
        on_delete=models.CASCADE,
        related_name="doctor_assignments",
        help_text="Patient assigned to the doctor.",
    )
    dataset_source = models.CharField(
        max_length=20,
        choices=Patient.DATASET_SOURCE_CHOICES,
        help_text="Which dataset this patient came from (denormalized for fast filtering).",
    )
    assigned_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["doctor", "dataset_source", "patient__patient_code"]
        # One patient → one doctor only. Prevents any overlap between doctors.
        unique_together = [["doctor", "patient"]]
        constraints = [
            models.UniqueConstraint(
                fields=["patient"],
                name="patient_assigned_to_one_doctor_only",
            )
        ]

    def __str__(self):
        return (
            f"Dr. {self.doctor.get_full_name()} → "
            f"{self.patient.patient_code} [{self.dataset_source}]"
        )
"""
apps/patients/models.py

WHY THIS FILE EXISTS:
  This file owns PATIENT HEALTH DATA — ECG records, diagnoses, splits.
  Think of it as the "medical records room" — only patient clinical data lives here.

WHAT STAYED:
  - Patient (demographics + diagnosis + split)
  - ECGRecord (the actual ECG file metadata)
  - All existing fields unchanged — NO DATA LOSS

WHY SPLIT THIS WAY:
  Patient = "who is the person and what is their ECG file"
  CardioAssessment = "what did the AI conclude about their heart"
  These are different concerns → different apps → easier to find + maintain.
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

    # diagnosis_class = mapped from raw diagnosis to 4 AI classes
    # Used internally by the AI model (Step 2 of training pipeline)
    # Not shown on doctor/patient screens
    diagnosis_class = models.CharField(
        max_length=10,
        choices=DIAGNOSIS_CLASS_CHOICES,
        null=True,
        blank=True,
        db_index=True,
        help_text="Mapped class: normal / mi / mimic / other"
    )

    # Any extra metadata from the dataset (JSON blob)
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

    # split = which bucket this record belongs to for AI training
    # Internal field — not visible on any public screen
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

    Created by POST /api/v1/patients/<id>/preprocess/
    One-to-one with ECGRecord — each record has at most one
    preprocessed version at any time.

    beats_file_path stores the .npy file location on disk.
    The actual beat tensor (num_beats, num_leads, 400) is too large
    for the database — it lives on the filesystem.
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
    # Beat tensor saved as .npy file
    beats_file_path = models.CharField(max_length=500, blank=True, null=True)

    # Shape info — stored as plain fields for fast API responses
    num_beats  = models.IntegerField(null=True, blank=True)
    num_leads  = models.IntegerField(null=True, blank=True)
    beat_length = models.IntegerField(default=400)

    # Sampling rate after resampling (always 500)
    sampling_rate = models.IntegerField(default=500)

    # Normalization stats (from training split) — stored as JSON lists
    # val/test records use these stats from the train record
    norm_mean = models.JSONField(null=True, blank=True)
    norm_std  = models.JSONField(null=True, blank=True)

    # Original sampling rate before resampling
    original_fs = models.IntegerField(null=True, blank=True)

    # ── Step 5 SQI fields — populated by run_sqi_gate command ────────────────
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

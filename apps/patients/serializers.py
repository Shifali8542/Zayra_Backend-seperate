"""
apps/patients/serializers.py
============================
WHY THIS FILE EXISTS:
  Converts Patient and ECGRecord model data into JSON for API responses.
  This file stays in patients/ because it serializes patient health data.

WHAT CHANGED vs BEFORE:
  - AIAnalysisResultSerializer is MOVED to apps/cardio_assessments/serializers.py
    (because AIAnalysisResult model moved there)
  - All other serializers: IDENTICAL logic, no change

SERIALIZERS HERE:
  ECGRecordSerializer    → used in patient list, patient detail, /me/ endpoints
  PatientListSerializer  → used in GET /api/v1/patients/ (doctor view)
  PatientDetailSerializer → used in GET /api/v1/patients/<id>/ (doctor view)
  PatientMeSerializer    → used in GET /api/v1/patients/me/ (patient self view)
"""

from rest_framework import serializers
from .models import Patient, ECGRecord, ProcessedECGRecord


class ECGRecordSerializer(serializers.ModelSerializer):
    """
    Serializes one ECG record.
    Note: 'split' and 'file_path' are excluded from API response —
    they are internal fields (AI training + server file paths).
    """
    class Meta:
        model = ECGRecord
        fields = [
            "id", "record_name", "sampling_rate", "num_channels",
            "channel_names", "num_samples", "duration_seconds", "split",
        ]


class PatientListSerializer(serializers.ModelSerializer):
    """
    Used in: GET /api/v1/patients/ (doctor gets list of all patients)
    Lightweight — only summary fields, no full ECG records.
    """
    record_count = serializers.IntegerField(source="ecg_records.count", read_only=True)

    class Meta:
        model = Patient
        fields = [
            "id", "patient_code", "age", "sex",
            "diagnosis", "diagnosis_class", "record_count",
        ]


class PatientDetailSerializer(serializers.ModelSerializer):
    """
    Used in: GET /api/v1/patients/<id>/ (doctor gets full patient detail)
    Includes nested ECG records list.
    """
    ecg_records = ECGRecordSerializer(many=True, read_only=True)
    record_count = serializers.IntegerField(source="ecg_records.count", read_only=True)

    class Meta:
        model = Patient
        fields = [
            "id", "patient_code", "age", "sex", "diagnosis",
            "extra_info", "ecg_records", "record_count",
        ]


class ProcessedECGRecordSerializer(serializers.ModelSerializer):
    record_name = serializers.CharField(source="ecg_record.record_name", read_only=True)

    class Meta:
        model = ProcessedECGRecord
        fields = [
            "id", "record_name", "status",
            "num_beats", "num_leads", "beat_length",
            "sampling_rate", "original_fs",
            "error_message", "processed_at",
        ]


class PatientMeSerializer(serializers.ModelSerializer):
    """
    Used in: GET /api/v1/patients/me/ (patient sees their own data)
    Same as detail but explicitly named for clarity and future customization.
    """
    ecg_records = ECGRecordSerializer(many=True, read_only=True)
    record_count = serializers.IntegerField(source="ecg_records.count", read_only=True)

    class Meta:
        model = Patient
        fields = [
            "id", "patient_code", "age", "sex", "diagnosis",
            "extra_info", "ecg_records", "record_count",
        ]

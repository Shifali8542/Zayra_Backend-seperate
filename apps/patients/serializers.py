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
from .utils.code_descriptions import describe_snomed, describe_scp

class ECGRecordSerializer(serializers.ModelSerializer):
    """
    Serializes one ECG record.
    Note: 'file_path' is excluded (internal server path).
    'split' is kept — useful for doctor to see which records are in train/val/test.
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
    Lightweight — summary fields only.

    dataset_source + dataset_source_display expose which dataset
    the patient came from, so the frontend can show a colored tag on
    each patient card (PTB / PTB-XL / CPSC / Georgia).

    display_diagnosis — human-readable diagnosis name for ALL datasets:
      - CPSC / Georgia  → converts SNOMED codes via describe_snomed()
      - PTB-XL / PTB    → Patient.diagnosis is already human-readable
    Reuses describe_snomed() from code_descriptions — no duplicate logic.
    """
    record_count = serializers.IntegerField(source="ecg_records.count", read_only=True)
    dataset_source_display = serializers.CharField(
        source="get_dataset_source_display", read_only=True
    )
    display_diagnosis = serializers.SerializerMethodField()

    class Meta:
        model = Patient
        fields = [
            "id", "patient_code", "age", "sex",
            "diagnosis", "diagnosis_class", "record_count",
            "dataset_source", "dataset_source_display",
            "display_diagnosis",
        ]

    def get_display_diagnosis(self, obj: Patient) -> str | None:
        """
        Returns a single human-readable diagnosis string for the patient list card.
        CPSC/Georgia patients have raw SNOMED codes in Patient.diagnosis — convert
        the first code to a readable name. PTB/PTB-XL already have readable text.
        """
        extra = obj.extra_info or {}
        if obj.dataset_source in ("cpsc_2018", "georgia_12lead"):
            names = describe_snomed(extra.get("snomed_codes"))
            return names[0] if names else obj.diagnosis
        # PTB Diagnostic + PTB-XL: diagnosis field is already human-readable
        return obj.diagnosis


class PatientDetailSerializer(serializers.ModelSerializer):
    """
    Used in: GET /api/v1/patients/<id>/ (doctor gets full patient detail)
    Includes nested ECG records list.

    dataset_source + dataset_source_display — dataset tag shown on detail screen.

    NEW: `diagnoses` — a ready-to-render list of human-readable condition names
    derived from SNOMED codes (CPSC/Georgia) or SCP codes (PTB-XL). The frontend
    just renders this as a bullet list, no mapping logic needed.
    """
    ecg_records = ECGRecordSerializer(many=True, read_only=True)
    record_count = serializers.IntegerField(source="ecg_records.count", read_only=True)
    dataset_source_display = serializers.CharField(
        source="get_dataset_source_display", read_only=True
    )
    diagnoses = serializers.SerializerMethodField()

    class Meta:
        model = Patient
        fields = [
            "id", "patient_code", "age", "sex", "diagnosis",
            "diagnosis_class", "extra_info", "ecg_records", "record_count",
            "dataset_source", "dataset_source_display",
            "diagnoses",
        ]

    def get_diagnoses(self, obj: Patient) -> list[str]:
        """
        Build a human-readable diagnosis list based on the patient's dataset.

        - CPSC / Georgia  → enrich SNOMED codes from extra_info["snomed_codes"]
        - PTB-XL          → enrich SCP codes from extra_info["scp_codes"] (if present)
        - PTB Diagnostic  → already human-readable; fall back to the `diagnosis` field

        Always returns a list (empty if nothing available) so the frontend
        never needs null-checking.
        """
        extra = obj.extra_info or {}

        # CPSC + Georgia store SNOMED codes
        if obj.dataset_source in ("cpsc_2018", "georgia_12lead"):
            return describe_snomed(extra.get("snomed_codes"))

        # PTB-XL stores SCP codes (if your ingestion later saves them)
        if obj.dataset_source == "ptb_xl":
            scp = extra.get("scp_codes")
            if scp:
                return describe_scp(scp)
            # Fallback: PTB-XL patients where only `diagnosis` is available
            return [obj.diagnosis] if obj.diagnosis else []

        # PTB Diagnostic already has English text in `diagnosis`
        if obj.dataset_source == "ptb_diagnostic" and obj.diagnosis:
            return [obj.diagnosis]

        return []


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

    NEW: `diagnoses` — human-readable list (same logic as PatientDetailSerializer).
    """
    ecg_records = ECGRecordSerializer(many=True, read_only=True)
    record_count = serializers.IntegerField(source="ecg_records.count", read_only=True)
    diagnoses = serializers.SerializerMethodField()

    class Meta:
        model = Patient
        fields = [
            "id", "patient_code", "age", "sex", "diagnosis",
            "extra_info", "ecg_records", "record_count",
            "diagnoses",
        ]

    def get_diagnoses(self, obj: Patient) -> list[str]:
        """Reuses the same PatientDetailSerializer logic for consistency."""
        return PatientDetailSerializer.get_diagnoses(self, obj)

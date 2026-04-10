from rest_framework import serializers
from .models import Patient, ECGRecord, AIAnalysisResult
class ECGRecordSerializer(serializers.ModelSerializer):
    class Meta:
        model = ECGRecord
        fields = [
            "id", "record_name", "sampling_rate", "num_channels",
            "channel_names", "num_samples", "duration_seconds",
        ]


class PatientListSerializer(serializers.ModelSerializer):
    record_count = serializers.IntegerField(source="ecg_records.count", read_only=True)

    class Meta:
        model = Patient
        fields = [
            "id", "patient_code", "age", "sex", "diagnosis", "record_count",
        ]


class PatientDetailSerializer(serializers.ModelSerializer):
    ecg_records = ECGRecordSerializer(many=True, read_only=True)

    class Meta:
        model = Patient
        fields = [
            "id", "patient_code", "age", "sex", "diagnosis",
            "extra_info", "ecg_records",
        ]


class AIAnalysisResultSerializer(serializers.ModelSerializer):
    class Meta:
        model = AIAnalysisResult
        fields = [
            "id", "risk_level", "risk_score",
            "findings", "differential",
            "narrative", "recommendation",
            "created_at",
        ]


class PatientMeSerializer(serializers.ModelSerializer):
    """
    Used only by /me/ endpoints.
    Same shape as PatientDetailSerializer — frontend can reuse same screen.
    """
    ecg_records = ECGRecordSerializer(many=True, read_only=True)
    record_count = serializers.IntegerField(source="ecg_records.count", read_only=True)

    class Meta:
        model = Patient
        fields = [
            "id", "patient_code", "age", "sex", "diagnosis",
            "extra_info", "ecg_records", "record_count",
        ]


class PatientMeSerializer(serializers.ModelSerializer):
    """
    Used exclusively for /api/v1/patients/me/ — the logged-in patient's own data.
    Same shape as PatientDetailSerializer so the frontend can reuse the same screen.
    """
    ecg_records = ECGRecordSerializer(many=True, read_only=True)
    record_count = serializers.IntegerField(source="ecg_records.count", read_only=True)

    class Meta:
        model = Patient
        fields = [
            "id", "patient_code", "age", "sex", "diagnosis",
            "extra_info", "ecg_records", "record_count",
        ]

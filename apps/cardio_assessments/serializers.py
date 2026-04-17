from rest_framework import serializers
from .models import STElevationResult


class LeadResultSerializer(serializers.Serializer):
    lead          = serializers.CharField()
    elevation_mm  = serializers.FloatField(allow_null=True)
    status        = serializers.CharField()
    note          = serializers.CharField()


class STElevationResultSerializer(serializers.ModelSerializer):
    lead_results = LeadResultSerializer(many=True, read_only=True)

    class Meta:
        model = STElevationResult
        fields = [
            "id",
            "overall_status",
            "overall_status_note",
            "stemi_suspected",
            "affected_region",
            "lead_results",
            "reciprocal_leads",
            "reciprocal_note",
            "confidence_score",
            "data_source",
            "analyzed_at",
            "updated_at",
        ]


class STElevationSummarySerializer(serializers.ModelSerializer):
    class Meta:
        model = STElevationResult
        fields = [
            "id",
            "overall_status",
            "stemi_suspected",
            "affected_region",
            "confidence_score",
            "analyzed_at",
        ]
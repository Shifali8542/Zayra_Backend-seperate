from django.contrib import admin
from .models import STElevationResult


@admin.register(STElevationResult)
class STElevationResultAdmin(admin.ModelAdmin):
    list_display = [
        "ecg_record", "overall_status", "stemi_suspected",
        "affected_region", "confidence_score", "analyzed_at",
    ]
    list_filter   = ["overall_status", "stemi_suspected", "affected_region", "data_source"]
    search_fields = ["ecg_record__patient__patient_code", "ecg_record__record_name"]
    readonly_fields = ["analyzed_at", "updated_at"]
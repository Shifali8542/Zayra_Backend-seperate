# Register your models here.
from django.contrib import admin
from .models import Patient, ECGRecord, AIAnalysisResult


@admin.register(Patient)
class PatientAdmin(admin.ModelAdmin):
    list_display = ["patient_code", "age", "sex", "diagnosis", "created_at"]
    search_fields = ["patient_code", "diagnosis"]
    list_filter = ["sex", "diagnosis"]


@admin.register(ECGRecord)
class ECGRecordAdmin(admin.ModelAdmin):
    list_display = ["patient", "record_name", "sampling_rate", "num_channels", "duration_seconds"]
    search_fields = ["record_name", "patient__patient_code"]


@admin.register(AIAnalysisResult)
class AIAnalysisResultAdmin(admin.ModelAdmin):
    list_display = ["ecg_record", "risk_level", "risk_score", "created_at"]
    list_filter = ["risk_level"]
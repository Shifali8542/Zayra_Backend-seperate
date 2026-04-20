# apps/patients/admin.py
# AIAnalysisResult moved to cardio_assessments — removed from here

from django.contrib import admin
from .models import Patient, ECGRecord

@admin.register(Patient)
class PatientAdmin(admin.ModelAdmin):
    list_display = ["patient_code", "age", "sex", "diagnosis", "diagnosis_class", "created_at"]
    search_fields = ["patient_code", "diagnosis"]
    list_filter = ["sex", "diagnosis_class"]

@admin.register(ECGRecord)
class ECGRecordAdmin(admin.ModelAdmin):
    list_display = ["patient", "record_name", "sampling_rate", "num_channels", "duration_seconds", "split"]
    search_fields = ["record_name", "patient__patient_code"]
    list_filter = ["split"]

from .models import ProcessedECGRecord

@admin.register(ProcessedECGRecord)
class ProcessedECGRecordAdmin(admin.ModelAdmin):
    list_display = ["ecg_record", "status", "num_beats", "num_leads", "sampling_rate", "original_fs", "processed_at"]
    list_filter  = ["status"]
    search_fields = ["ecg_record__record_name", "ecg_record__patient__patient_code"]
    readonly_fields = ["beats_file_path", "norm_mean", "norm_std", "processed_at", "created_at"]
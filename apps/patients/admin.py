"""
apps/patients/admin.py

WHAT CHANGED:
  - Added DoctorPatientAssignment to admin panel.
  - All existing admin registrations (if any) are unchanged.
"""

from django.contrib import admin
from .models import Patient, ECGRecord, ProcessedECGRecord, DoctorPatientAssignment


@admin.register(Patient)
class PatientAdmin(admin.ModelAdmin):
    list_display  = ["patient_code", "age", "sex", "diagnosis_class", "dataset_source"]
    list_filter   = ["diagnosis_class", "dataset_source", "sex"]
    search_fields = ["patient_code", "diagnosis"]
    ordering      = ["patient_code"]


@admin.register(ECGRecord)
class ECGRecordAdmin(admin.ModelAdmin):
    list_display  = ["record_name", "patient", "sampling_rate", "num_channels", "split"]
    list_filter   = ["split"]
    search_fields = ["record_name", "patient__patient_code"]


@admin.register(ProcessedECGRecord)
class ProcessedECGRecordAdmin(admin.ModelAdmin):
    list_display = ["ecg_record", "status", "num_beats", "sampling_rate", "sqi_applied"]
    list_filter  = ["status", "sqi_applied"]


@admin.register(DoctorPatientAssignment)
class DoctorPatientAssignmentAdmin(admin.ModelAdmin):
    """
    Admin panel for doctor-patient assignments.
    Allows admins to view and manage who is assigned to whom.
    """
    list_display   = ["doctor", "patient", "dataset_source", "assigned_at"]
    list_filter    = ["dataset_source", "doctor"]
    search_fields  = ["doctor__email", "patient__patient_code"]
    ordering       = ["doctor", "dataset_source"]
    raw_id_fields  = ["doctor", "patient"]

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("doctor", "patient")
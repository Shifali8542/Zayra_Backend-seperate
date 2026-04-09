from django.urls import path
from . import views

urlpatterns = [
    # Patient endpoints
    path("", views.patient_list, name="patient-list"),
    path("summary/", views.diagnosis_summary, name="diagnosis-summary"),
    path("<int:patient_id>/", views.patient_detail, name="patient-detail"),
    path("<int:patient_id>/records/", views.patient_records, name="patient-records"),
    path("<int:patient_id>/waveform/", views.patient_waveform, name="patient-waveform"),
    path("<int:patient_id>/clinical-info/", views.patient_clinical_info, name="patient-clinical-info"),
    path("<int:patient_id>/report/", views.patient_ecg_report, name="patient-ecg-report"),
    path("<int:patient_id>/ai-analysis/", views.patient_ai_analysis, name="patient-ai-analysis"),
]

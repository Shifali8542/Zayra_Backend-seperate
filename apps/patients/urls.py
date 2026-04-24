"""
apps/patients/urls.py
=====================
WHY THIS FILE EXISTS:
  Routes all patient health data endpoints.
ENDPOINTS:
  Patient /me/ routes (must come BEFORE <int:patient_id> routes):
    GET /api/v1/patients/me/                     → patient_me
    GET /api/v1/patients/me/waveform/            → patient_me_waveform
    GET /api/v1/patients/me/clinical-info/       → patient_me_clinical_info
    GET /api/v1/patients/me/report/              → patient_me_report

  Doctor routes:
    GET /api/v1/patients/                        → patient_list
    GET /api/v1/patients/summary/                → diagnosis_summary
    GET /api/v1/patients/split-stats/            → split_stats
    GET /api/v1/patients/dataset-overview/       → dataset_overview (per-dataset stats)
    GET /api/v1/patients/<id>/                   → patient_detail
    GET /api/v1/patients/<id>/records/           → patient_records
    GET /api/v1/patients/<id>/waveform/          → patient_waveform
    GET /api/v1/patients/<id>/clinical-info/     → patient_clinical_info
    GET /api/v1/patients/<id>/report/            → patient_ecg_report (PDF)
    GET /api/v1/patients/<id>/waveform-analysis/    → patient_waveform_analysis
    GET /api/v1/patients/<id>/waveform-annotations/ → patient_waveform_annotations

NOTE: /ai-analysis/ is now at /api/v1/assessments/ (see config/urls.py)
"""

from django.urls import path
from . import views

urlpatterns = [
    # /me/ routes MUST come before <int:patient_id>/ routes
    path("me/",               views.patient_me,               name="patient-me"),
    path("me/waveform/",      views.patient_me_waveform,      name="patient-me-waveform"),
    path("me/clinical-info/", views.patient_me_clinical_info, name="patient-me-clinical-info"),
    path("me/report/",        views.patient_me_report,        name="patient-me-report"),

    # Doctor routes
    path("",                                    views.patient_list,              name="patient-list"),
    path("summary/",                            views.diagnosis_summary,         name="diagnosis-summary"),
    path("split-stats/",                        views.split_stats,               name="split-stats"),
    path("dataset-overview/",                   views.dataset_overview,          name="dataset-overview"),
    path("<int:patient_id>/",                   views.patient_detail,            name="patient-detail"),
    path("<int:patient_id>/records/",           views.patient_records,           name="patient-records"),
    path("<int:patient_id>/waveform/",          views.patient_waveform,          name="patient-waveform"),
    path("<int:patient_id>/clinical-info/",     views.patient_clinical_info,     name="patient-clinical-info"),
    path("<int:patient_id>/report/",            views.patient_ecg_report,        name="patient-report"),
    path("<int:patient_id>/waveform-analysis/",     views.patient_waveform_analysis,     name="patient-waveform-analysis"),
    path("<int:patient_id>/waveform-annotations/",  views.patient_waveform_annotations,  name="patient-waveform-annotations"),
    path("<int:patient_id>/preprocess/",        views.preprocess_patient,         name="patient-preprocess"),
    path("<int:patient_id>/preprocess-status/", views.preprocess_status,          name="patient-preprocess-status"),
]

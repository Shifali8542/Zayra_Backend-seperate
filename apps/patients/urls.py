from django.urls import path
from . import views

urlpatterns = [
    # /me/ routes MUST come before <int:patient_id>/ routes
    # Django matches top-down — 'me' would wrongly hit the int pattern if placed after
    path("me/",               views.patient_me,               name="patient-me"),
    path("me/waveform/",      views.patient_me_waveform,      name="patient-me-waveform"),
    path("me/clinical-info/", views.patient_me_clinical_info, name="patient-me-clinical-info"),
    path("me/ai-analysis/",   views.patient_me_ai_analysis,   name="patient-me-ai-analysis"),
    path("me/report/",        views.patient_me_report,        name="patient-me-report"),
    # Doctor routes (AllowAny)
    path("",                                views.patient_list,          name="patient-list"),
    path("summary/",                        views.diagnosis_summary,     name="diagnosis-summary"),
    path("<int:patient_id>/",               views.patient_detail,        name="patient-detail"),
    path("<int:patient_id>/records/",       views.patient_records,       name="patient-records"),
    path("<int:patient_id>/waveform/",      views.patient_waveform,      name="patient-waveform"),
    path("<int:patient_id>/clinical-info/", views.patient_clinical_info, name="patient-clinical-info"),
    path("<int:patient_id>/report/",        views.patient_ecg_report,    name="patient-report"),
    path("<int:patient_id>/ai-analysis/",   views.patient_ai_analysis,   name="patient-ai-analysis"),
    path("<int:patient_id>/waveform-analysis/",  views.patient_waveform_analysis,  name="patient-waveform-analysis"),
    path("split-stats/", views.split_stats, name="split-stats"),
]
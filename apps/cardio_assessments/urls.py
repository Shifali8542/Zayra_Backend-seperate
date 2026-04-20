from django.urls import path
from . import views

urlpatterns = [
    # ─── AI Analysis (Orinn) ──────────────────────────────────
    path("me/ai-analysis/",                              views.patient_me_ai_analysis, name="me-ai-analysis"),
    path("patients/<int:patient_id>/ai-analysis/",       views.patient_ai_analysis,    name="patient-ai-analysis"),

    # ─── ST Elevation ─────────────────────────────────────────
    # summary and /me/ must come before <int:patient_id> routes
    path("st-elevation/summary/",                        views.st_elevation_summary,   name="st-summary"),
    path("st-elevation/me/",                             views.patient_me_st_result,   name="st-me"),
    path("st-elevation/<int:patient_id>/analyze/",       views.analyze_patient_st,     name="st-analyze"),
    path("st-elevation/<int:patient_id>/result/",        views.get_patient_st_result,  name="st-result"),
]
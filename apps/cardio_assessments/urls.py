from django.urls import path
from . import views

urlpatterns = [
    path(
        "st-elevation/summary/",
        views.st_elevation_summary,
        name="st-summary",
    ),
    path(
        "st-elevation/me/",
        views.patient_me_st_result,
        name="st-me",
    ),
    path(
        "st-elevation/<int:patient_id>/analyze/",
        views.analyze_patient_st,
        name="st-analyze",
    ),
    path(
        "st-elevation/<int:patient_id>/result/",
        views.get_patient_st_result,
        name="st-result",
    ),
]
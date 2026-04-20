"""
config/urls.py
==============
WHY THIS FILE EXISTS:
  The master URL router for the entire ZAYRA backend.
  Includes all app-level URL configurations.

WHAT CHANGED vs BEFORE:
  - "assessments/" URL prefix now points to cardio_assessments.urls
    (previously assessments/ was an empty app)
  - All other routes: IDENTICAL

URL STRUCTURE:
  /admin/                             → Django admin panel
  /api/v1/auth/                       → users.urls (login, register, profile)
  /api/v1/patients/                   → patients.urls (ECG data, waveforms)
  /api/v1/assessments/                → cardio_assessments.urls (AI analysis)
  /api/v1/reports/                    → reports.urls
  /api/v1/notifications/              → notifications.urls
  /api/schema/                        → drf-spectacular schema
  /api/docs/                          → Swagger UI
  /api/redoc/                         → ReDoc UI
"""

from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import (
    SpectacularAPIView,
    SpectacularRedocView,
    SpectacularSwaggerView,
)

urlpatterns = [
    # Admin panel
    path("admin/", admin.site.urls),

    # API v1
    path("api/v1/", include([
        # Authentication (login, register, profile)
        path("auth/",          include("apps.users.urls")),

        # Patient ECG data (waveforms, records, clinical info, reports)
        path("patients/",      include("apps.patients.urls")),

        # Cardiac AI assessments (Orinn AI analysis, ST analysis)
        path("assessments/",   include("apps.cardio_assessments.urls")),

        # PDF reports (future: report history, export)
        path("reports/",       include("apps.reports.urls")),

        # Notifications (alerts, push)
        path("notifications/", include("apps.notifications.urls")),
    ])),

    # API Documentation
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/",   SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"),
    path("api/redoc/",  SpectacularRedocView.as_view(url_name="schema"), name="redoc"),
]

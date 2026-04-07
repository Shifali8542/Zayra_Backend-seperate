"""
URL configuration for ZAYRA - Cardio Health AI project.
"""
from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import (
    SpectacularAPIView,
    SpectacularRedocView,
    SpectacularSwaggerView,
)

urlpatterns = [
    # Admin
    path("admin/", admin.site.urls),

    # API v1
    path("api/v1/", include([
        path("auth/", include("apps.users.urls")),
        path("patients/", include("apps.patients.urls")),
        path("assessments/", include("apps.cardio_assessments.urls")),
        path("reports/", include("apps.reports.urls")),
        path("notifications/", include("apps.notifications.urls")),
    ])),

    # API Documentation
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"),
    path("api/redoc/", SpectacularRedocView.as_view(url_name="schema"), name="redoc"),
]
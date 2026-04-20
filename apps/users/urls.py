"""
apps/users/urls.py
==================
WHY THIS FILE EXISTS:
  Routes all authentication-related endpoints.
ENDPOINTS:
  POST /api/v1/auth/register/user/   → Patient registration
  POST /api/v1/auth/register/doctor/ → Doctor registration
  POST /api/v1/auth/login/           → Login, returns JWT tokens
  POST /api/v1/auth/logout/          → Blacklists refresh token
  GET  /api/v1/auth/profile/         → Current user profile
  POST /api/v1/auth/token/refresh/   → Refresh JWT access token
"""

from django.urls import path
from rest_framework_simplejwt.views import TokenRefreshView
from . import views

urlpatterns = [
    path("register/user/",   views.register_patient, name="register-patient"),
    path("register/doctor/", views.register_doctor,  name="register-doctor"),
    path("login/",           views.login,            name="login"),
    path("logout/",          views.logout,           name="logout"),
    path("profile/",         views.profile,          name="profile"),
    path("token/refresh/",   TokenRefreshView.as_view(), name="token-refresh"),
]

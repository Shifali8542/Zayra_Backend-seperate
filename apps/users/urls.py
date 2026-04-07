from django.urls import path
from rest_framework_simplejwt.views import TokenRefreshView
from . import views

urlpatterns = [
    path("register/user/", views.register_patient, name="register-patient"),
    path("register/doctor/", views.register_doctor, name="register-doctor"),
    path("login/", views.login, name="login"),
    path("logout/", views.logout, name="logout"),
    path("profile/", views.profile, name="profile"),
    path("token/refresh/", TokenRefreshView.as_view(), name="token-refresh"),
]
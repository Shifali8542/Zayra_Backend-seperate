"""
apps/users/permissions.py
=========================
WHY THIS FILE EXISTS:
  
  This file is imported by ALL other apps (patients, doctors, cardio_assessments)
  to control who can access what.

  doctors/views.py  → imports IsDoctor
  patients/views.py → imports IsPatientWithProfile
  cardio_assessments/views.py → imports IsDoctor

NO LOGIC CHANGE: Same permission logic, just moved to correct location.
"""

from rest_framework.permissions import BasePermission


class IsDoctor(BasePermission):
    """
    Allows access only to users with role = doctor or admin.
    Blocks patients from calling doctor-facing endpoints.

    Used on:
    - GET /api/v1/patients/           (patient list)
    - GET /api/v1/patients/<id>/      (patient detail)
    - GET /api/v1/patients/<id>/waveform/
    - GET /api/v1/patients/<id>/ai-analysis/
    - All doctor-facing cardio_assessment endpoints
    """
    message = "Access denied. Doctor or admin role required."

    def has_permission(self, request, view):
        return (
            request.user
            and request.user.is_authenticated
            and request.user.role in ("doctor", "admin")
        )


class IsPatientWithProfile(BasePermission):
    """
    Allows access only to users with role = patient
    AND who have a linked patient_profile.

    Used on:
    - GET /api/v1/patients/me/
    - GET /api/v1/patients/me/waveform/
    - GET /api/v1/patients/me/ai-analysis/
    - GET /api/v1/patients/me/report/
    """
    message = "Access denied. Valid patient account with linked profile required."

    def has_permission(self, request, view):
        return (
            request.user
            and request.user.is_authenticated
            and request.user.role == "patient"
            and getattr(request.user, "patient_profile", None) is not None
        )


class IsAdminUser(BasePermission):
    """
    Allows access only to admin users.
    Used for system-level endpoints like split verification, audit logs.
    """
    message = "Access denied. Admin role required."

    def has_permission(self, request, view):
        return (
            request.user
            and request.user.is_authenticated
            and request.user.role == "admin"
        )


class IsDoctorOrPatientOwner(BasePermission):
    """
    Doctors can access any patient record.
    Patients can only access their own record.
    Used on endpoints where both roles should have access but with different scope.
    """
    message = "Access denied."

    def has_permission(self, request, view):
        return request.user and request.user.is_authenticated

    def has_object_permission(self, request, view, obj):
        if request.user.role in ("doctor", "admin"):
            return True
        # Patient can only access their own Patient object
        if request.user.role == "patient":
            profile = getattr(request.user, "patient_profile", None)
            return profile is not None and profile.id == obj.id
        return False

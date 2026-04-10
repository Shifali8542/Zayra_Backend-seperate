from rest_framework.permissions import BasePermission


class IsDoctor(BasePermission):
    """
    Allows access only to users with role = doctor or admin.
    Blocks patients from calling doctor-facing endpoints.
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
    """
    message = "Access denied. Valid patient account required."

    def has_permission(self, request, view):
        return (
            request.user
            and request.user.is_authenticated
            and request.user.role == "patient"
            and getattr(request.user, "patient_profile", None) is not None
        )
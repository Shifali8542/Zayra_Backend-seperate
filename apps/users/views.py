"""
apps/users/views.py

WHAT CHANGED (Doctor-Patient Assignment feature):
  - profile() view: patient_count now shows only assigned patients for the
    logged-in doctor (not total DB count). ecg_record_count follows the same.
  - All other views (register_patient, register_doctor, login, logout):
    COMPLETELY UNCHANGED.
"""

from django.contrib.auth import get_user_model
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework_simplejwt.tokens import RefreshToken

from .serializers import (
    PatientRegistrationSerializer,
    DoctorRegistrationSerializer,
    LoginSerializer,
    UserProfileSerializer,
)

User = get_user_model()


@api_view(["POST"])
@permission_classes([AllowAny])
def register_patient(request):
    """POST /api/v1/auth/register/user/"""
    serializer = PatientRegistrationSerializer(data=request.data)
    if serializer.is_valid():
        user = serializer.save()
        tokens = RefreshToken.for_user(user)
        return Response({
            "message": "Patient registered successfully",
            "user": UserProfileSerializer(user).data,
            "access": str(tokens.access_token),
            "refresh": str(tokens),
        }, status=status.HTTP_201_CREATED)
    return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


@api_view(["POST"])
@permission_classes([AllowAny])
def register_doctor(request):
    """POST /api/v1/auth/register/doctor/"""
    serializer = DoctorRegistrationSerializer(data=request.data)
    if serializer.is_valid():
        user = serializer.save()
        tokens = RefreshToken.for_user(user)
        return Response({
            "message": "Doctor registered successfully",
            "user": UserProfileSerializer(user).data,
            "access": str(tokens.access_token),
            "refresh": str(tokens),
        }, status=status.HTTP_201_CREATED)
    return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


@api_view(["POST"])
@permission_classes([AllowAny])
def login(request):
    """POST /api/v1/auth/login/"""
    serializer = LoginSerializer(data=request.data)
    if not serializer.is_valid():
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    email = serializer.validated_data["email"].strip().lower()
    password = serializer.validated_data["password"]

    try:
        user_obj = User.objects.get(email__iexact=email)
    except User.DoesNotExist:
        return Response(
            {"detail": "Invalid email or password"},
            status=status.HTTP_401_UNAUTHORIZED,
        )

    if not user_obj.check_password(password):
        return Response(
            {"detail": "Invalid email or password"},
            status=status.HTTP_401_UNAUTHORIZED,
        )

    tokens = RefreshToken.for_user(user_obj)
    return Response({
        "message": "Login successful",
        "user": UserProfileSerializer(user_obj).data,
        "access": str(tokens.access_token),
        "refresh": str(tokens),
    })


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def logout(request):
    """POST /api/v1/auth/logout/"""
    try:
        refresh_token = request.data.get("refresh")
        if refresh_token:
            token = RefreshToken(refresh_token)
            token.blacklist()
        return Response({"message": "Logged out successfully"})
    except Exception:
        return Response({"message": "Logged out"})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def profile(request):
    """
    GET /api/v1/auth/profile/
    Returns logged-in user profile.

    CHANGED: patient_count and ecg_record_count now reflect ONLY the
    logged-in doctor's assigned patients (not total DB count).
    This makes the dashboard cards accurate for each doctor.
    """
    data = UserProfileSerializer(request.user).data

    if request.user.role in ("doctor", "admin"):
        from apps.patients.models import Patient, ECGRecord, DoctorPatientAssignment

        if request.user.role == "admin":
            # Admin sees totals across all patients
            data["patient_count"]    = Patient.objects.count()
            data["ecg_record_count"] = ECGRecord.objects.count()
        else:
            # Doctor sees only their assigned patients
            assigned_ids = DoctorPatientAssignment.objects.filter(
                doctor=request.user
            ).values_list("patient_id", flat=True)

            data["patient_count"]    = len(assigned_ids)
            data["ecg_record_count"] = ECGRecord.objects.filter(
                patient_id__in=assigned_ids
            ).count()

    return Response(data)
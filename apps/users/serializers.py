"""
apps/users/serializers.py
=========================
WHY THIS FILE EXISTS:
  Handles serialization for user registration, login, and profile.
  This file stays in users/ because it deals with User model (auth, identity).

  NO LOGIC CHANGE — exact same serializers as before.
  Only thing changed: UserProfileSerializer now also includes is_doctor/is_patient
  helper flags for the frontend to use for routing decisions.
"""

from rest_framework import serializers
from django.contrib.auth import get_user_model

User = get_user_model()


class UserProfileSerializer(serializers.ModelSerializer):
    """
    Used in: login response, profile endpoint, registration response.
    Returns safe public fields only — never password.
    """
    is_doctor = serializers.BooleanField(read_only=True)
    is_patient = serializers.BooleanField(read_only=True)

    class Meta:
        model = User
        fields = [
            "id", "email", "first_name", "last_name",
            "phone", "role", "created_at",
            # Doctor fields (null for patients)
            "specialization", "license_number", "hospital_name",
            "years_of_experience", "qualification",
            # Role helpers for frontend routing
            "is_doctor", "is_patient",
        ]
        extra_kwargs = {
            "specialization": {"default": None},
            "license_number": {"default": None},
            "hospital_name": {"default": None},
            "years_of_experience": {"default": None},
            "qualification": {"default": None},
        }


class PatientRegistrationSerializer(serializers.ModelSerializer):
    """
    Used on: POST /api/v1/auth/register/user/
    Creates a new user with role = "patient".
    """
    confirm_password = serializers.CharField(write_only=True)
    date_of_birth = serializers.DateField(
        input_formats=["%d/%m/%Y", "%Y-%m-%d"],
        required=False,
        allow_null=True,
    )

    class Meta:
        model = User
        fields = [
            "first_name", "last_name", "email", "phone",
            "password", "confirm_password",
            "date_of_birth", "gender", "blood_group", "emergency_contact",
        ]
        extra_kwargs = {
            "password": {"write_only": True},
        }

    def validate(self, data):
        if data["password"] != data.pop("confirm_password"):
            raise serializers.ValidationError({"confirm_password": "Passwords don't match"})
        if User.objects.filter(email=data["email"]).exists():
            raise serializers.ValidationError({"email": "Email already registered"})
        return data

    def create(self, validated_data):
        user = User.objects.create_user(
            username=validated_data["email"],
            email=validated_data["email"],
            password=validated_data["password"],
            first_name=validated_data.get("first_name", ""),
            last_name=validated_data.get("last_name", ""),
            phone=validated_data.get("phone", ""),
            role="patient",
            date_of_birth=validated_data.get("date_of_birth"),
            gender=validated_data.get("gender", ""),
            blood_group=validated_data.get("blood_group", ""),
            emergency_contact=validated_data.get("emergency_contact", ""),
        )
        return user


class DoctorRegistrationSerializer(serializers.ModelSerializer):
    """
    Used on: POST /api/v1/auth/register/doctor/
    Creates a new user with role = "doctor".
    """
    confirm_password = serializers.CharField(write_only=True)

    class Meta:
        model = User
        fields = [
            "first_name", "last_name", "email", "phone",
            "password", "confirm_password",
            "specialization", "license_number", "hospital_name",
            "years_of_experience", "qualification",
        ]
        extra_kwargs = {
            "password": {"write_only": True},
        }

    def validate(self, data):
        if data["password"] != data.pop("confirm_password"):
            raise serializers.ValidationError({"confirm_password": "Passwords don't match"})
        if User.objects.filter(email=data["email"]).exists():
            raise serializers.ValidationError({"email": "Email already registered"})
        return data

    def create(self, validated_data):
        user = User.objects.create_user(
            username=validated_data["email"],
            email=validated_data["email"],
            password=validated_data["password"],
            first_name=validated_data.get("first_name", ""),
            last_name=validated_data.get("last_name", ""),
            phone=validated_data.get("phone", ""),
            role="doctor",
            specialization=validated_data.get("specialization", ""),
            license_number=validated_data.get("license_number", ""),
            hospital_name=validated_data.get("hospital_name", ""),
            years_of_experience=validated_data.get("years_of_experience"),
            qualification=validated_data.get("qualification", ""),
        )
        return user


class LoginSerializer(serializers.Serializer):
    """Used on: POST /api/v1/auth/login/"""
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True)

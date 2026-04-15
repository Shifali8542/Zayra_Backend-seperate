from rest_framework import serializers
from django.contrib.auth import get_user_model

User = get_user_model()


class UserProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = [
            "id", "email", "first_name", "last_name",
            "phone", "role", "created_at",
            "specialization", "license_number", "hospital_name",
            "years_of_experience", "qualification",
        ]
        extra_kwargs = {
            "specialization": {"default": None},
            "license_number": {"default": None},
            "hospital_name": {"default": None},
            "years_of_experience": {"default": None},
            "qualification": {"default": None},
        }


class PatientRegistrationSerializer(serializers.ModelSerializer):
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
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True)
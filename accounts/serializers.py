from decimal import Decimal

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from .models import ProviderProfile, User
from .services import register_user


class UserSerializer(serializers.ModelSerializer):
    rate_per_minute = serializers.DecimalField(
        source="provider_profile.rate_per_minute",
        max_digits=10,
        decimal_places=2,
        read_only=True,
        allow_null=True,
    )

    class Meta:
        model = User
        fields = ["id", "username", "email", "role", "rate_per_minute"]


class RegistrationSerializer(serializers.ModelSerializer):
    password = serializers.CharField(
        write_only=True, trim_whitespace=False, style={"input_type": "password"}
    )
    rate_per_minute = serializers.DecimalField(
        max_digits=10, decimal_places=2, min_value=Decimal("0.01"), required=False
    )

    class Meta:
        model = User
        fields = ["username", "email", "password", "role", "rate_per_minute"]

    def validate(self, attrs):
        candidate = User(username=attrs["username"], email=attrs.get("email", ""))
        try:
            validate_password(attrs["password"], user=candidate)
        except DjangoValidationError as exc:
            raise serializers.ValidationError({"password": list(exc.messages)}) from exc

        is_provider = attrs.get("role") == User.Role.PROVIDER
        if is_provider and "rate_per_minute" not in attrs:
            raise serializers.ValidationError(
                {"rate_per_minute": "Providers must set a per-minute rate."}
            )
        if not is_provider and "rate_per_minute" in attrs:
            raise serializers.ValidationError(
                {"rate_per_minute": "Only providers have a per-minute rate."}
            )
        return attrs

    def create(self, validated_data):
        return register_user(**validated_data)


class ProviderSerializer(serializers.ModelSerializer):
    rate_per_minute = serializers.DecimalField(
        source="provider_profile.rate_per_minute",
        max_digits=10,
        decimal_places=2,
        read_only=True,
    )

    class Meta:
        model = User
        fields = ["id", "username", "rate_per_minute"]


class ProviderProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProviderProfile
        fields = ["rate_per_minute", "updated_at"]
        read_only_fields = ["updated_at"]

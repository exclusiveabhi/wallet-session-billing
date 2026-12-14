from rest_framework import serializers

from accounts.models import User

from .models import ConsultationSession

bookable_providers = User.objects.filter(
    role=User.Role.PROVIDER, is_active=True, provider_profile__isnull=False
)


class ParticipantSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["id", "username"]


class ConsultationSessionSerializer(serializers.ModelSerializer):
    user = ParticipantSerializer(read_only=True)
    provider = ParticipantSerializer(read_only=True)

    class Meta:
        model = ConsultationSession
        fields = [
            "id",
            "status",
            "user",
            "provider",
            "rate_per_minute",
            "billed_minutes",
            "billed_amount",
            "talk_time_seconds",
            "ended_by",
            "end_reason",
            "created_at",
            "assigned_at",
            "accepted_at",
            "started_at",
            "ended_at",
        ]
        read_only_fields = fields


class SessionCreateSerializer(serializers.Serializer):
    provider_id = serializers.PrimaryKeyRelatedField(
        queryset=bookable_providers, source="provider", required=False
    )


class SessionAssignSerializer(serializers.Serializer):
    provider_id = serializers.PrimaryKeyRelatedField(queryset=bookable_providers, source="provider")

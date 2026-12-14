from decimal import Decimal

from rest_framework import serializers

from .models import LedgerEntry, Recharge, Wallet


class WalletSerializer(serializers.ModelSerializer):
    class Meta:
        model = Wallet
        fields = ["balance", "updated_at"]


class LedgerEntrySerializer(serializers.ModelSerializer):
    recharge = serializers.SlugRelatedField(slug_field="reference", read_only=True)

    class Meta:
        model = LedgerEntry
        fields = [
            "id",
            "entry_type",
            "amount",
            "balance_after",
            "recharge",
            "session",
            "minute",
            "created_at",
        ]


class RechargeSerializer(serializers.ModelSerializer):
    class Meta:
        model = Recharge
        fields = ["reference", "amount", "status", "created_at", "settled_at"]
        read_only_fields = ["reference", "status", "created_at", "settled_at"]
        extra_kwargs = {"amount": {"min_value": Decimal("0.01")}}


class PaymentCallbackSerializer(serializers.Serializer):
    reference = serializers.CharField(max_length=40)
    status = serializers.ChoiceField(choices=[Recharge.Status.SUCCESS, Recharge.Status.FAILED])

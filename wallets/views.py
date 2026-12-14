from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsUserRole

from .models import LedgerEntry, Recharge, Wallet
from .serializers import (
    LedgerEntrySerializer,
    PaymentCallbackSerializer,
    RechargeSerializer,
    WalletSerializer,
)
from .services import settle_recharge
from .signatures import is_valid_signature


class WalletView(generics.RetrieveAPIView):
    serializer_class = WalletSerializer
    permission_classes = [IsUserRole]

    def get_object(self):
        return get_object_or_404(Wallet, user=self.request.user)


class LedgerView(generics.ListAPIView):
    serializer_class = LedgerEntrySerializer
    permission_classes = [IsUserRole]

    def get_queryset(self):
        return LedgerEntry.objects.filter(wallet__user=self.request.user).select_related("recharge")


class RechargeListCreateView(generics.ListCreateAPIView):
    serializer_class = RechargeSerializer
    permission_classes = [IsUserRole]

    def get_queryset(self):
        return Recharge.objects.filter(user=self.request.user)

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)


class PaymentCallbackView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(
        request=PaymentCallbackSerializer,
        responses=RechargeSerializer,
        parameters=[
            OpenApiParameter(
                "X-Signature",
                location=OpenApiParameter.HEADER,
                required=True,
                description="HMAC-SHA256 of the raw request body, hex encoded.",
            )
        ],
    )
    def post(self, request):
        if not is_valid_signature(request.body, request.headers.get("X-Signature", "")):
            raise PermissionDenied("Invalid callback signature.")

        serializer = PaymentCallbackSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        recharge = get_object_or_404(Recharge, reference=serializer.validated_data["reference"])
        recharge = settle_recharge(recharge, status=serializer.validated_data["status"])
        return Response(RechargeSerializer(recharge).data)

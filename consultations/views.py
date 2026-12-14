from django.db.models import Q
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from accounts.permissions import IsUserRole

from . import services
from .models import ConsultationSession
from .serializers import (
    ConsultationSessionSerializer,
    SessionAssignSerializer,
    SessionCreateSerializer,
)


class ConsultationSessionViewSet(
    mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet
):
    serializer_class = ConsultationSessionSerializer
    queryset = ConsultationSession.objects.select_related("user", "provider")

    def get_queryset(self):
        account = self.request.user
        return super().get_queryset().filter(Q(user=account) | Q(provider=account))

    def get_permissions(self):
        if self.action == "create":
            return [IsUserRole()]
        return super().get_permissions()

    @extend_schema(request=SessionCreateSerializer, responses={201: ConsultationSessionSerializer})
    def create(self, request):
        serializer = SessionCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        session = services.create_session(
            user=request.user, provider=serializer.validated_data.get("provider")
        )
        return Response(self.get_serializer(session).data, status=status.HTTP_201_CREATED)

    @extend_schema(request=SessionAssignSerializer)
    @action(detail=True, methods=["post"])
    def assign(self, request, pk=None):
        serializer = SessionAssignSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        session = services.assign_session(
            self.get_object(), actor=request.user, provider=serializer.validated_data["provider"]
        )
        return Response(self.get_serializer(session).data)

    @extend_schema(request=None)
    @action(detail=True, methods=["post"])
    def accept(self, request, pk=None):
        session = services.accept_session(self.get_object(), actor=request.user)
        return Response(self.get_serializer(session).data)

    @extend_schema(request=None)
    @action(detail=True, methods=["post"])
    def start(self, request, pk=None):
        session = services.start_session(self.get_object(), actor=request.user)
        return Response(self.get_serializer(session).data)

    @extend_schema(request=None)
    @action(detail=True, methods=["post"])
    def end(self, request, pk=None):
        session = services.end_session(self.get_object(), actor=request.user)
        return Response(self.get_serializer(session).data)

    @extend_schema(request=None)
    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        session = services.cancel_session(self.get_object(), actor=request.user)
        return Response(self.get_serializer(session).data)

    @extend_schema(request=None)
    @action(detail=True, methods=["post"])
    def bill(self, request, pk=None):
        session = services.bill_session(self.get_object())
        return Response(self.get_serializer(session).data)

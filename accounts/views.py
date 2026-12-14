from drf_spectacular.utils import extend_schema
from rest_framework import generics, status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from .models import User
from .permissions import IsProviderRole
from .serializers import (
    ProviderProfileSerializer,
    ProviderSerializer,
    RegistrationSerializer,
    UserSerializer,
)


class RegistrationView(generics.CreateAPIView):
    serializer_class = RegistrationSerializer
    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(responses={201: UserSerializer})
    def post(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        return Response(UserSerializer(user).data, status=status.HTTP_201_CREATED)


class CurrentUserView(generics.RetrieveAPIView):
    serializer_class = UserSerializer

    def get_object(self):
        return self.request.user


class ProviderListView(generics.ListAPIView):
    serializer_class = ProviderSerializer
    queryset = (
        User.objects.filter(role=User.Role.PROVIDER, is_active=True)
        .select_related("provider_profile")
        .order_by("username")
    )


class ProviderProfileView(generics.RetrieveUpdateAPIView):
    serializer_class = ProviderProfileSerializer
    permission_classes = [IsProviderRole]
    http_method_names = ["get", "patch", "options"]

    def get_object(self):
        return self.request.user.provider_profile

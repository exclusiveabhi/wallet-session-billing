from django.urls import path
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from .views import CurrentUserView, ProviderListView, ProviderProfileView, RegistrationView

urlpatterns = [
    path("auth/register/", RegistrationView.as_view(), name="register"),
    path("auth/token/", TokenObtainPairView.as_view(), name="token"),
    path("auth/token/refresh/", TokenRefreshView.as_view(), name="token-refresh"),
    path("auth/me/", CurrentUserView.as_view(), name="me"),
    path("providers/", ProviderListView.as_view(), name="providers"),
    path("providers/me/", ProviderProfileView.as_view(), name="provider-profile"),
]

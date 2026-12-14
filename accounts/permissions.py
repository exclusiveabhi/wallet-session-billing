from rest_framework.permissions import BasePermission

from .models import User


class IsUserRole(BasePermission):
    message = "Only users can perform this action."

    def has_permission(self, request, view) -> bool:
        return request.user.is_authenticated and request.user.role == User.Role.USER


class IsProviderRole(BasePermission):
    message = "Only providers can perform this action."

    def has_permission(self, request, view) -> bool:
        return request.user.is_authenticated and request.user.role == User.Role.PROVIDER

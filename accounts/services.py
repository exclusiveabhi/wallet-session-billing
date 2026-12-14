from decimal import Decimal

from django.db import transaction

from .models import ProviderProfile, User


@transaction.atomic
def register_user(
    *,
    username: str,
    password: str,
    role: str = User.Role.USER,
    email: str = "",
    rate_per_minute: Decimal | None = None,
) -> User:
    user = User.objects.create_user(username=username, email=email, password=password, role=role)
    if role == User.Role.PROVIDER:
        ProviderProfile.objects.create(user=user, rate_per_minute=rate_per_minute)
    return user

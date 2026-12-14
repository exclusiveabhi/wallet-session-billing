from decimal import Decimal

from django.contrib.auth.models import AbstractUser
from django.core.validators import MinValueValidator
from django.db import models


class User(AbstractUser):
    class Role(models.TextChoices):
        USER = "user", "User"
        PROVIDER = "provider", "Provider"

    role = models.CharField(max_length=16, choices=Role.choices, default=Role.USER)


class ProviderProfile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="provider_profile")
    rate_per_minute = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(rate_per_minute__gt=0),
                name="provider_rate_positive",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.user.username} ({self.rate_per_minute}/min)"

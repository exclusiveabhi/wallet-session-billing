from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import Q


class SessionStatus(models.TextChoices):
    UNASSIGNED = "unassigned", "Unassigned"
    ASSIGNED = "assigned", "Assigned"
    ACCEPTED_BY_PROVIDER = "accepted_by_provider", "Accepted by provider"
    IN_PROGRESS = "in_progress", "In progress"
    COMPLETED = "completed", "Completed"
    CANCELLED = "cancelled", "Cancelled"


class EndedBy(models.TextChoices):
    USER = "user", "User"
    PROVIDER = "provider", "Provider"
    SYSTEM = "system", "System"


class EndReason(models.TextChoices):
    REQUESTED = "requested", "Requested"
    INSUFFICIENT_BALANCE = "insufficient_balance", "Insufficient balance"


ALLOWED_TRANSITIONS: dict[str, frozenset[str]] = {
    SessionStatus.UNASSIGNED: frozenset({SessionStatus.ASSIGNED, SessionStatus.CANCELLED}),
    SessionStatus.ASSIGNED: frozenset(
        {SessionStatus.ACCEPTED_BY_PROVIDER, SessionStatus.CANCELLED}
    ),
    SessionStatus.ACCEPTED_BY_PROVIDER: frozenset(
        {SessionStatus.IN_PROGRESS, SessionStatus.CANCELLED}
    ),
    SessionStatus.IN_PROGRESS: frozenset({SessionStatus.COMPLETED}),
    SessionStatus.COMPLETED: frozenset(),
    SessionStatus.CANCELLED: frozenset(),
}


class ConsultationSession(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="consultation_sessions",
    )
    provider = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="provided_sessions",
    )
    status = models.CharField(
        max_length=32, choices=SessionStatus.choices, default=SessionStatus.UNASSIGNED
    )
    rate_per_minute = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    billed_minutes = models.PositiveIntegerField(default=0)
    billed_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    talk_time_seconds = models.PositiveIntegerField(null=True, blank=True)
    ended_by = models.CharField(max_length=16, choices=EndedBy.choices, blank=True)
    end_reason = models.CharField(max_length=32, choices=EndReason.choices, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    assigned_at = models.DateTimeField(null=True, blank=True)
    accepted_at = models.DateTimeField(null=True, blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    ended_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["status"])]
        constraints = [
            models.UniqueConstraint(
                fields=["user"],
                condition=Q(status="in_progress"),
                name="one_in_progress_session_per_user",
            ),
        ]

    def __str__(self) -> str:
        return f"Session {self.pk} ({self.status})"

    def can_transition_to(self, status: str) -> bool:
        return status in ALLOWED_TRANSITIONS[self.status]

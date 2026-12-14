import logging
from datetime import datetime

from django.db import transaction
from django.utils import timezone

from accounts.models import ProviderProfile, User
from common.exceptions import DomainError, ForbiddenError
from wallets.services import InsufficientBalance, lock_wallet

from .billing import charge_minutes, completed_minutes, started_minutes
from .models import ConsultationSession, EndedBy, EndReason, SessionStatus

logger = logging.getLogger(__name__)

MINIMUM_PREPAID_MINUTES = 5


class InvalidTransition(DomainError):
    code = "invalid_transition"


class SessionNotActive(DomainError):
    code = "session_not_active"


class ActiveSessionExists(DomainError):
    code = "active_session_exists"


class ActionNotAllowed(ForbiddenError):
    code = "action_not_allowed"


def create_session(*, user: User, provider: User | None = None) -> ConsultationSession:
    with transaction.atomic():
        session = ConsultationSession.objects.create(user=user)
        if provider is not None:
            _assign(session, provider)
    return session


def assign_session(
    session: ConsultationSession, *, actor: User, provider: User
) -> ConsultationSession:
    with transaction.atomic():
        session = _lock(session)
        _require_booking_user(session, actor, "assign")
        _assign(session, provider)
    return session


def accept_session(session: ConsultationSession, *, actor: User) -> ConsultationSession:
    with transaction.atomic():
        session = _lock(session)
        if actor.pk != session.provider_id:
            raise ActionNotAllowed("Only the assigned provider can accept this session.")
        _check_transition(session, SessionStatus.ACCEPTED_BY_PROVIDER, "accept")
        session.status = SessionStatus.ACCEPTED_BY_PROVIDER
        session.accepted_at = timezone.now()
        session.save()
    return session


def start_session(session: ConsultationSession, *, actor: User) -> ConsultationSession:
    with transaction.atomic():
        session = _lock(session)
        _require_booking_user(session, actor, "start")
        _check_transition(session, SessionStatus.IN_PROGRESS, "start")

        wallet = lock_wallet(session.user_id)
        if ConsultationSession.objects.filter(
            user_id=session.user_id, status=SessionStatus.IN_PROGRESS
        ).exists():
            raise ActiveSessionExists("You already have a session in progress.")

        rate = ProviderProfile.objects.values_list("rate_per_minute", flat=True).get(
            user_id=session.provider_id
        )
        minimum_balance = rate * MINIMUM_PREPAID_MINUTES
        if wallet.balance < minimum_balance:
            raise InsufficientBalance(
                f"Starting this session needs a balance of at least {minimum_balance} "
                f"({MINIMUM_PREPAID_MINUTES} minutes at {rate} per minute). "
                f"Current balance is {wallet.balance}."
            )

        session.status = SessionStatus.IN_PROGRESS
        session.rate_per_minute = rate
        session.started_at = timezone.now()
        session.save()
    return session


def end_session(session: ConsultationSession, *, actor: User) -> ConsultationSession:
    with transaction.atomic():
        session = _lock(session)
        ended_by = _participant_role(session, actor)
        _check_transition(session, SessionStatus.COMPLETED, "end")

        now = timezone.now()
        wallet = lock_wallet(session.user_id)
        if charge_minutes(session, wallet, up_to=started_minutes(session.started_at, now)):
            _complete(session, ended_at=now, ended_by=ended_by, reason=EndReason.REQUESTED)
        else:
            _end_for_insufficient_balance(session, ended_at=now)
    return session


def cancel_session(session: ConsultationSession, *, actor: User) -> ConsultationSession:
    with transaction.atomic():
        session = _lock(session)
        cancelled_by = _participant_role(session, actor)
        _check_transition(session, SessionStatus.CANCELLED, "cancel")
        session.status = SessionStatus.CANCELLED
        session.ended_at = timezone.now()
        session.ended_by = cancelled_by
        session.end_reason = EndReason.REQUESTED
        session.save()
    return session


def bill_session(session: ConsultationSession) -> ConsultationSession:
    """Charge the minutes that have elapsed since the last billing run.

    Safe to call any number of times: each minute is charged once. If the wallet
    cannot pay for the next minute, the system ends the session.
    """
    with transaction.atomic():
        session = _lock(session)
        if session.status != SessionStatus.IN_PROGRESS:
            raise SessionNotActive(
                f"Cannot bill a session that is {session.get_status_display().lower()}."
            )

        now = timezone.now()
        wallet = lock_wallet(session.user_id)
        paid = charge_minutes(session, wallet, up_to=completed_minutes(session.started_at, now))
        if paid and wallet.balance >= session.rate_per_minute:
            session.save()
        else:
            _end_for_insufficient_balance(session, ended_at=now)
    return session


def _lock(session: ConsultationSession) -> ConsultationSession:
    return ConsultationSession.objects.select_for_update().get(pk=session.pk)


def _assign(session: ConsultationSession, provider: User) -> None:
    _check_transition(session, SessionStatus.ASSIGNED, "assign")
    session.status = SessionStatus.ASSIGNED
    session.provider = provider
    session.assigned_at = timezone.now()
    session.save()


def _check_transition(session: ConsultationSession, target: str, action: str) -> None:
    if not session.can_transition_to(target):
        raise InvalidTransition(
            f"Cannot {action} a session that is {session.get_status_display().lower()}."
        )


def _require_booking_user(session: ConsultationSession, actor: User, action: str) -> None:
    if actor.pk != session.user_id:
        raise ActionNotAllowed(f"Only the user who booked this session can {action} it.")


def _participant_role(session: ConsultationSession, actor: User) -> str:
    if actor.pk == session.user_id:
        return EndedBy.USER
    if session.provider_id is not None and actor.pk == session.provider_id:
        return EndedBy.PROVIDER
    raise ActionNotAllowed("You are not a participant in this session.")


def _end_for_insufficient_balance(session: ConsultationSession, *, ended_at: datetime) -> None:
    _complete(
        session, ended_at=ended_at, ended_by=EndedBy.SYSTEM, reason=EndReason.INSUFFICIENT_BALANCE
    )
    logger.info("Session %s ended by the system: insufficient balance.", session.pk)


def _complete(
    session: ConsultationSession, *, ended_at: datetime, ended_by: str, reason: str
) -> None:
    session.status = SessionStatus.COMPLETED
    session.ended_at = ended_at
    session.ended_by = ended_by
    session.end_reason = reason
    session.talk_time_seconds = int((ended_at - session.started_at).total_seconds())
    session.save()

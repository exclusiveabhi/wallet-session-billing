import json
from datetime import UTC, datetime
from decimal import Decimal

from django.urls import reverse
from rest_framework.test import APIClient

from consultations import services as sessions
from consultations.models import ConsultationSession
from wallets.models import LedgerEntry, Recharge, Wallet
from wallets.services import settle_recharge
from wallets.signatures import sign

PASSWORD = "Cons-ult-2026!"
START = datetime(2026, 1, 5, 10, 0, tzinfo=UTC)


def fund_wallet(user, amount: str) -> None:
    recharge = Recharge.objects.create(user=user, amount=Decimal(amount))
    settle_recharge(recharge, status=Recharge.Status.SUCCESS)


def balance_of(user) -> Decimal:
    return Wallet.objects.get(user=user).balance


def session_debits(session: ConsultationSession) -> list[Decimal]:
    return list(
        LedgerEntry.objects.filter(session=session)
        .order_by("minute")
        .values_list("amount", flat=True)
    )


def accepted_session(user, provider) -> ConsultationSession:
    session = sessions.create_session(user=user, provider=provider)
    return sessions.accept_session(session, actor=provider)


def started_session(user, provider) -> ConsultationSession:
    return sessions.start_session(accepted_session(user, provider), actor=user)


def post_payment_callback(reference: str, status: str, *, signature: str | None = None):
    body = json.dumps({"reference": reference, "status": status}).encode()
    return APIClient().post(
        reverse("payment-callback"),
        data=body,
        content_type="application/json",
        HTTP_X_SIGNATURE=sign(body) if signature is None else signature,
    )


def session_url(session_id: int, action: str | None = None) -> str:
    if action is None:
        return reverse("session-detail", args=[session_id])
    return reverse(f"session-{action}", args=[session_id])

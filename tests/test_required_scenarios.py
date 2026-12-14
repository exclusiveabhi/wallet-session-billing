from datetime import timedelta
from decimal import Decimal

from django.urls import reverse

from consultations.models import ConsultationSession
from wallets.models import LedgerEntry

from .support import (
    START,
    accepted_session,
    balance_of,
    fund_wallet,
    post_payment_callback,
    session_debits,
    session_url,
    started_session,
)


def test_user_with_less_than_five_minutes_of_balance_cannot_start(user, provider, user_client):
    fund_wallet(user, "249.99")
    session = accepted_session(user, provider)

    response = user_client.post(session_url(session.id, "start"))

    assert response.status_code == 400
    assert response.json()["code"] == "insufficient_balance"
    session.refresh_from_db()
    assert session.status == "accepted_by_provider"
    assert session.started_at is None
    assert balance_of(user) == Decimal("249.99")


def test_happy_path_bills_two_minutes_and_debits_the_wallet(
    user, provider, user_client, provider_client, time_machine
):
    time_machine.move_to(START, tick=False)

    recharge = user_client.post(reverse("wallet-recharges"), {"amount": "500.00"})
    assert recharge.status_code == 201
    assert post_payment_callback(recharge.json()["reference"], "success").status_code == 200
    assert balance_of(user) == Decimal("500.00")

    created = user_client.post(reverse("session-list"), {"provider_id": provider.id})
    assert created.status_code == 201
    assert created.json()["status"] == "assigned"
    session_id = created.json()["id"]

    assert provider_client.post(session_url(session_id, "accept")).status_code == 200
    started = user_client.post(session_url(session_id, "start"))
    assert started.status_code == 200
    assert started.json()["rate_per_minute"] == "50.00"

    for _ in range(2):
        time_machine.shift(timedelta(minutes=1))
        assert user_client.post(session_url(session_id, "bill")).status_code == 200

    ended = user_client.post(session_url(session_id, "end"))

    assert ended.status_code == 200
    body = ended.json()
    assert body["status"] == "completed"
    assert body["ended_by"] == "user"
    assert body["end_reason"] == "requested"
    assert body["billed_minutes"] == 2
    assert body["billed_amount"] == "100.00"
    assert body["talk_time_seconds"] == 120
    assert balance_of(user) == Decimal("400.00")
    session = ConsultationSession.objects.get(pk=session_id)
    assert session_debits(session) == [Decimal("50.00"), Decimal("50.00")]


def test_session_ends_automatically_when_balance_cannot_cover_next_minute(
    user, provider, user_client, time_machine
):
    time_machine.move_to(START, tick=False)
    fund_wallet(user, "290.00")
    session = started_session(user, provider)

    time_machine.shift(timedelta(minutes=5))
    response = user_client.post(session_url(session.id, "bill"))

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "completed"
    assert body["ended_by"] == "system"
    assert body["end_reason"] == "insufficient_balance"
    assert body["billed_minutes"] == 5
    assert body["billed_amount"] == "250.00"
    assert body["talk_time_seconds"] == 300
    assert balance_of(user) == Decimal("40.00")


def test_ending_a_session_before_it_starts_returns_400(user, provider, user_client):
    session = accepted_session(user, provider)

    response = user_client.post(session_url(session.id, "end"))

    assert response.status_code == 400
    assert response.json() == {
        "detail": "Cannot end a session that is accepted by provider.",
        "code": "invalid_transition",
    }
    session.refresh_from_db()
    assert session.status == "accepted_by_provider"


def test_duplicate_success_callback_credits_the_wallet_once(user, user_client):
    recharge = user_client.post(reverse("wallet-recharges"), {"amount": "300.00"})
    reference = recharge.json()["reference"]

    first = post_payment_callback(reference, "success")
    second = post_payment_callback(reference, "success")

    assert first.status_code == 200
    assert second.status_code == 200
    assert second.json()["status"] == "success"
    assert balance_of(user) == Decimal("300.00")
    assert LedgerEntry.objects.filter(recharge__reference=reference).count() == 1


def test_billing_the_same_minute_twice_charges_once(user, provider, user_client, time_machine):
    time_machine.move_to(START, tick=False)
    fund_wallet(user, "500.00")
    session = started_session(user, provider)

    time_machine.shift(timedelta(minutes=1, seconds=10))
    first = user_client.post(session_url(session.id, "bill"))
    second = user_client.post(session_url(session.id, "bill"))

    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json()["billed_minutes"] == 1
    assert second.json()["billed_minutes"] == 1
    assert balance_of(user) == Decimal("450.00")
    assert session_debits(session) == [Decimal("50.00")]

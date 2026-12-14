from datetime import timedelta
from decimal import Decimal
from io import StringIO

import pytest
from django.core.management import call_command
from django.db import DatabaseError, IntegrityError, transaction

from consultations.billing import completed_minutes, started_minutes
from consultations.management.commands import bill_active_sessions
from consultations.services import bill_session
from wallets.models import LedgerEntry, Wallet

from .support import (
    START,
    accepted_session,
    balance_of,
    fund_wallet,
    session_debits,
    session_url,
    started_session,
)


@pytest.mark.parametrize(
    ("elapsed", "completed", "started"),
    [
        (timedelta(0), 0, 0),
        (timedelta(seconds=1), 0, 1),
        (timedelta(seconds=59), 0, 1),
        (timedelta(minutes=1), 1, 1),
        (timedelta(minutes=1, microseconds=1), 1, 2),
        (timedelta(minutes=2, seconds=30), 2, 3),
        (timedelta(seconds=-5), 0, 0),
    ],
)
def test_minute_counting(elapsed, completed, started):
    assert completed_minutes(START, START + elapsed) == completed
    assert started_minutes(START, START + elapsed) == started


def test_ending_mid_minute_charges_the_started_minute(user, provider, user_client, time_machine):
    time_machine.move_to(START, tick=False)
    fund_wallet(user, "500.00")
    session = started_session(user, provider)

    time_machine.shift(timedelta(minutes=2, seconds=30))
    body = user_client.post(session_url(session.id, "end")).json()

    assert body["billed_minutes"] == 3
    assert body["billed_amount"] == "150.00"
    assert body["talk_time_seconds"] == 150
    assert balance_of(user) == Decimal("350.00")


def test_ending_with_minutes_the_wallet_cannot_pay_is_recorded_as_insufficient_balance(
    user, provider, user_client, time_machine
):
    time_machine.move_to(START, tick=False)
    fund_wallet(user, "250.00")
    session = started_session(user, provider)

    time_machine.shift(timedelta(minutes=5, seconds=5))
    body = user_client.post(session_url(session.id, "end")).json()

    assert body["status"] == "completed"
    assert body["ended_by"] == "system"
    assert body["end_reason"] == "insufficient_balance"
    assert body["billed_minutes"] == 5
    assert body["talk_time_seconds"] == 305
    assert balance_of(user) == Decimal("0.00")


def test_billing_catches_up_on_missed_minutes(user, provider, time_machine):
    time_machine.move_to(START, tick=False)
    fund_wallet(user, "500.00")
    session = started_session(user, provider)

    time_machine.shift(timedelta(minutes=3))
    session = bill_session(session)

    assert session.status == "in_progress"
    assert session.billed_minutes == 3
    assert list(session.charges.order_by("minute").values_list("minute", flat=True)) == [1, 2, 3]
    assert balance_of(user) == Decimal("350.00")


def test_late_billing_charges_only_what_the_wallet_can_pay(user, provider, time_machine):
    time_machine.move_to(START, tick=False)
    fund_wallet(user, "290.00")
    session = started_session(user, provider)

    time_machine.shift(timedelta(minutes=7))
    session = bill_session(session)

    assert session.status == "completed"
    assert session.ended_by == "system"
    assert session.end_reason == "insufficient_balance"
    assert session.billed_minutes == 5
    assert session.talk_time_seconds == 420
    assert balance_of(user) == Decimal("40.00")


def test_recharge_during_a_session_keeps_it_running(user, provider, time_machine):
    time_machine.move_to(START, tick=False)
    fund_wallet(user, "290.00")
    session = started_session(user, provider)

    time_machine.shift(timedelta(minutes=4))
    session = bill_session(session)
    assert balance_of(user) == Decimal("90.00")

    fund_wallet(user, "100.00")
    time_machine.shift(timedelta(minutes=1))
    session = bill_session(session)

    assert session.status == "in_progress"
    assert session.billed_minutes == 5
    assert balance_of(user) == Decimal("140.00")


def test_billing_a_session_that_is_not_in_progress_returns_400(user, provider, user_client):
    session = accepted_session(user, provider)

    response = user_client.post(session_url(session.id, "bill"))

    assert response.status_code == 400
    assert response.json()["code"] == "session_not_active"


def test_database_rejects_a_second_charge_for_the_same_minute(user, provider, time_machine):
    time_machine.move_to(START, tick=False)
    fund_wallet(user, "500.00")
    session = started_session(user, provider)
    time_machine.shift(timedelta(minutes=1))
    bill_session(session)

    with pytest.raises(IntegrityError), transaction.atomic():
        LedgerEntry.objects.create(
            wallet=Wallet.objects.get(user=user),
            entry_type=LedgerEntry.EntryType.DEBIT,
            amount=Decimal("50.00"),
            balance_after=Decimal("400.00"),
            session=session,
            minute=1,
        )
    assert session_debits(session) == [Decimal("50.00")]


def test_database_rejects_a_negative_wallet_balance(user):
    with pytest.raises(IntegrityError), transaction.atomic():
        Wallet.objects.filter(user=user).update(balance=Decimal("-1.00"))


def test_billing_command_bills_every_session_in_progress(
    user, other_user, provider, other_provider, time_machine
):
    time_machine.move_to(START, tick=False)
    fund_wallet(user, "500.00")
    fund_wallet(other_user, "160.00")
    funded = started_session(user, provider)
    running_low = started_session(other_user, other_provider)

    time_machine.shift(timedelta(minutes=5))
    output = StringIO()
    call_command("bill_active_sessions", stdout=output)

    funded.refresh_from_db()
    running_low.refresh_from_db()
    assert funded.status == "in_progress"
    assert funded.billed_minutes == 5
    assert running_low.status == "completed"
    assert running_low.end_reason == "insufficient_balance"
    assert balance_of(other_user) == Decimal("10.00")
    assert (
        "Processed 2 session(s): 1 ended for insufficient balance, 0 failed." in output.getvalue()
    )


def test_billing_command_keeps_going_when_one_session_fails(
    user, other_user, provider, other_provider, time_machine, monkeypatch
):
    time_machine.move_to(START, tick=False)
    fund_wallet(user, "500.00")
    fund_wallet(other_user, "500.00")
    broken = started_session(user, provider)
    healthy = started_session(other_user, other_provider)

    def bill_or_fail(session):
        if session.pk == broken.pk:
            raise DatabaseError("connection lost")
        return bill_session(session)

    monkeypatch.setattr(bill_active_sessions, "bill_session", bill_or_fail)
    time_machine.shift(timedelta(minutes=2))
    output = StringIO()
    call_command("bill_active_sessions", stdout=output)

    healthy.refresh_from_db()
    assert healthy.billed_minutes == 2
    assert (
        "Processed 1 session(s): 0 ended for insufficient balance, 1 failed." in output.getvalue()
    )

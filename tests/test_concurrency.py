import threading
from collections.abc import Callable
from datetime import timedelta
from decimal import Decimal

import pytest
from django.db import connection, connections

from consultations import services as sessions
from consultations.models import ConsultationSession
from wallets.models import LedgerEntry, Recharge
from wallets.services import settle_recharge

from .support import START, accepted_session, balance_of, fund_wallet, started_session

pytestmark = [
    pytest.mark.django_db(transaction=True),
    pytest.mark.skipif(
        connection.vendor != "postgresql", reason="row-level locking needs PostgreSQL"
    ),
]


def run_concurrently(*calls: Callable[[], object]) -> list[Exception]:
    barrier = threading.Barrier(len(calls))
    errors: list[Exception] = []

    def worker(call):
        try:
            barrier.wait()
            call()
        except Exception as exc:
            errors.append(exc)
        finally:
            connections.close_all()

    threads = [threading.Thread(target=worker, args=(call,)) for call in calls]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return errors


def test_parallel_billing_charges_each_minute_once(user, provider, time_machine):
    time_machine.move_to(START, tick=False)
    fund_wallet(user, "500.00")
    session = started_session(user, provider)
    time_machine.shift(timedelta(minutes=3))

    errors = run_concurrently(*[lambda: sessions.bill_session(session)] * 5)

    assert errors == []
    session.refresh_from_db()
    assert session.billed_minutes == 3
    assert LedgerEntry.objects.filter(session=session).count() == 3
    assert balance_of(user) == Decimal("350.00")


def test_parallel_success_callbacks_credit_once(user):
    recharge = Recharge.objects.create(user=user, amount=Decimal("300.00"))

    errors = run_concurrently(
        *[lambda: settle_recharge(recharge, status=Recharge.Status.SUCCESS)] * 5
    )

    assert errors == []
    assert LedgerEntry.objects.filter(recharge=recharge).count() == 1
    assert balance_of(user) == Decimal("300.00")


def test_parallel_starts_leave_one_session_in_progress(user, provider, other_provider):
    fund_wallet(user, "1000.00")
    first = accepted_session(user, provider)
    second = accepted_session(user, other_provider)

    errors = run_concurrently(
        lambda: sessions.start_session(first, actor=user),
        lambda: sessions.start_session(second, actor=user),
    )

    assert [type(error) for error in errors] == [sessions.ActiveSessionExists]
    assert ConsultationSession.objects.filter(user=user, status="in_progress").count() == 1

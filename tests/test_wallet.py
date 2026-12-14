from datetime import timedelta
from decimal import Decimal

import pytest
from django.urls import reverse

from consultations.services import bill_session
from wallets.models import Recharge

from .support import START, balance_of, fund_wallet, post_payment_callback, started_session


@pytest.fixture
def reference(user_client):
    response = user_client.post(reverse("wallet-recharges"), {"amount": "200.00"})
    return response.json()["reference"]


def test_new_user_starts_with_an_empty_wallet(user_client):
    response = user_client.get(reverse("wallet"))

    assert response.status_code == 200
    assert response.json()["balance"] == "0.00"


def test_providers_have_no_wallet(provider_client):
    assert provider_client.get(reverse("wallet")).status_code == 403


def test_recharge_starts_pending_and_does_not_credit_yet(user, user_client):
    response = user_client.post(reverse("wallet-recharges"), {"amount": "200.00"})

    assert response.status_code == 201
    assert response.json()["status"] == "pending"
    assert response.json()["reference"].startswith("rch_")
    assert balance_of(user) == Decimal("0.00")


@pytest.mark.parametrize("amount", ["0", "-10", "12.345", "abc"])
def test_recharge_amount_must_be_positive_with_two_decimal_places(user_client, amount):
    response = user_client.post(reverse("wallet-recharges"), {"amount": amount})

    assert response.status_code == 400
    assert "amount" in response.json()


def test_failed_callback_does_not_credit_the_wallet(user, reference):
    response = post_payment_callback(reference, "failed")

    assert response.status_code == 200
    assert response.json()["status"] == "failed"
    assert balance_of(user) == Decimal("0.00")


def test_callback_with_invalid_signature_is_rejected(user, reference):
    response = post_payment_callback(reference, "success", signature="forged")

    assert response.status_code == 403
    assert Recharge.objects.get(reference=reference).status == "pending"
    assert balance_of(user) == Decimal("0.00")


def test_conflicting_callback_after_settlement_returns_409(user, reference):
    post_payment_callback(reference, "success")

    response = post_payment_callback(reference, "failed")

    assert response.status_code == 409
    assert response.json()["code"] == "recharge_already_settled"
    assert balance_of(user) == Decimal("200.00")


def test_callback_for_unknown_reference_returns_404(db):
    assert post_payment_callback("rch_unknown", "success").status_code == 404


def test_callback_rejects_pending_as_a_result(reference):
    response = post_payment_callback(reference, "pending")

    assert response.status_code == 400
    assert "status" in response.json()


def test_ledger_lists_credits_and_session_charges(user, provider, user_client, time_machine):
    time_machine.move_to(START, tick=False)
    fund_wallet(user, "300.00")
    session = started_session(user, provider)
    time_machine.shift(timedelta(minutes=1))
    bill_session(session)

    entries = user_client.get(reverse("wallet-ledger")).json()["results"]

    assert [(e["entry_type"], e["amount"], e["balance_after"]) for e in entries] == [
        ("debit", "50.00", "250.00"),
        ("credit", "300.00", "300.00"),
    ]
    assert entries[0]["session"] == session.id
    assert entries[0]["minute"] == 1

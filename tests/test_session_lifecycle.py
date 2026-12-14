from datetime import timedelta
from decimal import Decimal

import pytest
from django.urls import reverse

from consultations import services as sessions

from .support import (
    START,
    accepted_session,
    balance_of,
    fund_wallet,
    session_url,
    started_session,
)


def build_session(status: str, user, provider):
    if status == "unassigned":
        return sessions.create_session(user=user)
    if status == "assigned":
        return sessions.create_session(user=user, provider=provider)
    if status == "accepted_by_provider":
        return accepted_session(user, provider)
    if status == "cancelled":
        session = sessions.create_session(user=user, provider=provider)
        return sessions.cancel_session(session, actor=user)

    fund_wallet(user, "500.00")
    session = started_session(user, provider)
    if status == "completed":
        return sessions.end_session(session, actor=user)
    return session


def test_unassigned_session_moves_through_assign_and_accept(
    user, provider, user_client, provider_client
):
    created = user_client.post(reverse("session-list"), {})
    assert created.status_code == 201
    assert created.json()["status"] == "unassigned"
    assert created.json()["provider"] is None
    session_id = created.json()["id"]

    assigned = user_client.post(session_url(session_id, "assign"), {"provider_id": provider.id})
    assert assigned.status_code == 200
    assert assigned.json()["status"] == "assigned"
    assert assigned.json()["provider"] == {"id": provider.id, "username": provider.username}

    accepted = provider_client.post(session_url(session_id, "accept"))
    assert accepted.status_code == 200
    assert accepted.json()["status"] == "accepted_by_provider"


@pytest.mark.parametrize(
    ("status", "action", "actor"),
    [
        ("unassigned", "start", "user"),
        ("assigned", "start", "user"),
        ("assigned", "end", "provider"),
        ("accepted_by_provider", "assign", "user"),
        ("accepted_by_provider", "accept", "provider"),
        ("in_progress", "cancel", "user"),
        ("completed", "start", "user"),
        ("completed", "end", "provider"),
        ("cancelled", "accept", "provider"),
    ],
)
def test_invalid_transitions_are_rejected_with_400(
    status, action, actor, user, provider, client_for
):
    session = build_session(status, user, provider)
    client = client_for(user if actor == "user" else provider)

    response = client.post(session_url(session.id, action), {"provider_id": provider.id})

    assert response.status_code == 400
    assert response.json()["code"] == "invalid_transition"
    session.refresh_from_db()
    assert session.status == status


def test_only_the_booking_user_can_start_a_session(user, provider, provider_client):
    fund_wallet(user, "500.00")
    session = accepted_session(user, provider)

    response = provider_client.post(session_url(session.id, "start"))

    assert response.status_code == 403
    assert response.json()["code"] == "action_not_allowed"


def test_only_the_assigned_provider_can_accept(user, provider, user_client):
    session = sessions.create_session(user=user, provider=provider)

    response = user_client.post(session_url(session.id, "accept"))

    assert response.status_code == 403


def test_providers_cannot_book_sessions(provider_client, other_provider):
    response = provider_client.post(reverse("session-list"), {"provider_id": other_provider.id})

    assert response.status_code == 403
    assert response.json() == {
        "detail": "Only users can perform this action.",
        "code": "permission_denied",
    }


def test_sessions_are_hidden_from_non_participants(
    user, other_user, provider, other_provider, client_for
):
    session = accepted_session(user, provider)

    assert client_for(other_user).get(session_url(session.id)).status_code == 404
    assert client_for(other_provider).post(session_url(session.id, "end")).status_code == 404


def test_balance_of_exactly_five_minutes_is_enough_to_start(user, provider, user_client):
    fund_wallet(user, "250.00")
    session = accepted_session(user, provider)

    response = user_client.post(session_url(session.id, "start"))

    assert response.status_code == 200
    assert response.json()["status"] == "in_progress"


def test_user_cannot_have_two_sessions_in_progress(user, provider, other_provider, user_client):
    fund_wallet(user, "1000.00")
    started_session(user, provider)
    second = accepted_session(user, other_provider)

    response = user_client.post(session_url(second.id, "start"))

    assert response.status_code == 400
    assert response.json()["code"] == "active_session_exists"
    second.refresh_from_db()
    assert second.status == "accepted_by_provider"


def test_provider_can_end_the_session(user, provider, provider_client, time_machine):
    time_machine.move_to(START, tick=False)
    fund_wallet(user, "500.00")
    session = started_session(user, provider)

    time_machine.shift(timedelta(minutes=3))
    response = provider_client.post(session_url(session.id, "end"))

    body = response.json()
    assert response.status_code == 200
    assert body["status"] == "completed"
    assert body["ended_by"] == "provider"
    assert body["end_reason"] == "requested"
    assert body["billed_minutes"] == 3
    assert balance_of(user) == Decimal("350.00")


def test_either_participant_can_cancel_before_the_session_starts(
    user, provider, user_client, provider_client
):
    declined = sessions.create_session(user=user, provider=provider)
    withdrawn = accepted_session(user, provider)

    by_provider = provider_client.post(session_url(declined.id, "cancel"))
    by_user = user_client.post(session_url(withdrawn.id, "cancel"))

    assert by_provider.json()["status"] == "cancelled"
    assert by_provider.json()["ended_by"] == "provider"
    assert by_user.json()["status"] == "cancelled"
    assert by_user.json()["ended_by"] == "user"


def test_rate_is_fixed_once_the_session_starts(
    user, provider, user_client, provider_client, time_machine
):
    time_machine.move_to(START, tick=False)
    fund_wallet(user, "500.00")
    session = started_session(user, provider)

    rate_change = provider_client.patch(reverse("provider-profile"), {"rate_per_minute": "80.00"})
    assert rate_change.status_code == 200

    time_machine.shift(timedelta(minutes=2))
    response = user_client.post(session_url(session.id, "end"))

    assert response.json()["rate_per_minute"] == "50.00"
    assert response.json()["billed_amount"] == "100.00"
    assert balance_of(user) == Decimal("400.00")

from decimal import Decimal

from django.urls import reverse
from rest_framework.test import APIClient

from accounts.models import User
from wallets.models import Wallet

from .support import PASSWORD, balance_of, fund_wallet


def register(**payload):
    return APIClient().post(reverse("register"), {"password": PASSWORD, **payload})


def test_registering_a_user_creates_an_empty_wallet(db):
    response = register(username="meera", role="user")

    assert response.status_code == 201
    assert response.json()["role"] == "user"
    assert response.json()["rate_per_minute"] is None
    assert Wallet.objects.get(user__username="meera").balance == 0


def test_accounts_created_outside_registration_get_a_wallet(db):
    user = User.objects.create_user(username="walk_in", password=PASSWORD)

    fund_wallet(user, "100.00")

    assert balance_of(user) == Decimal("100.00")


def test_registering_a_provider_requires_a_rate(db):
    response = register(username="dr_khan", role="provider")

    assert response.status_code == 400
    assert "rate_per_minute" in response.json()


def test_users_cannot_set_a_rate(db):
    response = register(username="meera", role="user", rate_per_minute="20.00")

    assert response.status_code == 400
    assert "rate_per_minute" in response.json()


def test_weak_passwords_are_rejected(db):
    response = APIClient().post(
        reverse("register"), {"username": "meera", "password": "12345", "role": "user"}
    )

    assert response.status_code == 400
    assert "password" in response.json()


def test_registered_provider_is_listed_with_their_rate(user_client):
    register(username="dr_khan", role="provider", rate_per_minute="45.00")

    providers = user_client.get(reverse("providers")).json()["results"]

    assert [(p["username"], p["rate_per_minute"]) for p in providers] == [("dr_khan", "45.00")]
    assert not hasattr(User.objects.get(username="dr_khan"), "wallet")


def test_jwt_login_gives_access_to_the_api(db):
    register(username="meera", role="user")
    client = APIClient()

    tokens = client.post(reverse("token"), {"username": "meera", "password": PASSWORD}).json()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")
    response = client.get(reverse("me"))

    assert response.status_code == 200
    assert response.json()["username"] == "meera"


def test_api_requires_authentication(db):
    assert APIClient().get(reverse("wallet")).status_code == 401

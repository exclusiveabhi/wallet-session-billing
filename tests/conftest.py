from decimal import Decimal

import pytest
from rest_framework.test import APIClient

from accounts.models import User
from accounts.services import register_user

from .support import PASSWORD


@pytest.fixture(autouse=True)
def fast_password_hashing(settings):
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]


@pytest.fixture
def user(db):
    return register_user(username="asha", password=PASSWORD, role=User.Role.USER)


@pytest.fixture
def other_user(db):
    return register_user(username="rohan", password=PASSWORD, role=User.Role.USER)


@pytest.fixture
def provider(db):
    return register_user(
        username="dr_mehta",
        password=PASSWORD,
        role=User.Role.PROVIDER,
        rate_per_minute=Decimal("50.00"),
    )


@pytest.fixture
def other_provider(db):
    return register_user(
        username="dr_iyer",
        password=PASSWORD,
        role=User.Role.PROVIDER,
        rate_per_minute=Decimal("30.00"),
    )


@pytest.fixture
def client_for():
    def build(account: User) -> APIClient:
        client = APIClient()
        client.force_authenticate(account)
        return client

    return build


@pytest.fixture
def user_client(client_for, user):
    return client_for(user)


@pytest.fixture
def provider_client(client_for, provider):
    return client_for(provider)

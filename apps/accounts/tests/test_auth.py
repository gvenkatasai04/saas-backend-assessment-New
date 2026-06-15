from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from apps.core.factories import UserFactory

User = get_user_model()
pytestmark = pytest.mark.django_db


@pytest.fixture
def client():
    return APIClient()


def test_register_creates_user_and_returns_tokens(client):
    url = reverse("accounts:register")
    payload = {
        "email": "newuser@example.com",
        "password": "StrongPass123!",
        "first_name": "New",
        "last_name": "User",
    }

    response = client.post(url, payload, format="json")

    assert response.status_code == status.HTTP_201_CREATED
    assert "access" in response.data and "refresh" in response.data
    assert response.data["user"]["email"] == "newuser@example.com"
    assert User.objects.filter(email="newuser@example.com").exists()


def test_register_rejects_duplicate_email(client):
    UserFactory(email="dupe@example.com")
    url = reverse("accounts:register")

    response = client.post(
        url, {"email": "dupe@example.com", "password": "StrongPass123!"}, format="json"
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert "email" in response.data["message"]


def test_login_with_valid_credentials_returns_tokens(client):
    UserFactory(email="login@example.com", password="StrongPass123!")
    url = reverse("accounts:login")

    response = client.post(
        url, {"email": "login@example.com", "password": "StrongPass123!"}, format="json"
    )

    assert response.status_code == status.HTTP_200_OK
    assert "access" in response.data and "refresh" in response.data
    assert response.data["user"]["email"] == "login@example.com"


def test_login_with_invalid_credentials_fails(client):
    UserFactory(email="login2@example.com", password="StrongPass123!")
    url = reverse("accounts:login")

    response = client.post(
        url, {"email": "login2@example.com", "password": "WrongPass!"}, format="json"
    )

    assert response.status_code == status.HTTP_401_UNAUTHORIZED


def test_me_endpoint_requires_authentication(client):
    url = reverse("accounts:me")
    response = client.get(url)
    assert response.status_code == status.HTTP_401_UNAUTHORIZED


def test_me_endpoint_returns_current_user(client):
    user = UserFactory(email="me@example.com", password="StrongPass123!")
    client.force_authenticate(user=user)

    response = client.get(reverse("accounts:me"))

    assert response.status_code == status.HTTP_200_OK
    assert response.data["email"] == "me@example.com"


@patch("apps.accounts.views.verify_google_token")
def test_google_login_creates_user_on_first_login(mock_verify, client):
    mock_verify.return_value = {
        "provider_id": "google-123",
        "email": "googleuser@example.com",
        "first_name": "Google",
        "last_name": "User",
        "avatar_url": "https://example.com/avatar.png",
    }

    url = reverse("accounts:google-login")
    response = client.post(url, {"token": "fake-id-token"}, format="json")

    assert response.status_code == status.HTTP_200_OK
    assert response.data["created"] is True
    assert response.data["user"]["email"] == "googleuser@example.com"

    user = User.objects.get(email="googleuser@example.com")
    assert user.google_id == "google-123"
    assert user.auth_provider == "google"


@patch("apps.accounts.views.verify_microsoft_token")
def test_microsoft_login_links_existing_account_by_email(mock_verify, client):
    UserFactory(email="msuser@example.com", password="StrongPass123!")

    mock_verify.return_value = {
        "provider_id": "ms-456",
        "email": "msuser@example.com",
        "first_name": "MS",
        "last_name": "User",
        "avatar_url": None,
    }

    url = reverse("accounts:microsoft-login")
    response = client.post(url, {"token": "fake-access-token"}, format="json")

    assert response.status_code == status.HTTP_200_OK
    assert response.data["created"] is False

    user = User.objects.get(email="msuser@example.com")
    assert user.microsoft_id == "ms-456"


def test_change_password(client):
    user = UserFactory(email="changepass@example.com", password="OldPass123!")
    client.force_authenticate(user=user)

    response = client.post(
        reverse("accounts:change-password"),
        {"old_password": "OldPass123!", "new_password": "NewPass456!"},
        format="json",
    )

    assert response.status_code == status.HTTP_200_OK
    user.refresh_from_db()
    assert user.check_password("NewPass456!")

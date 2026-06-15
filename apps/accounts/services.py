"""
OAuth identity verification services.

These functions verify a token issued by an external identity provider and
return a normalized dict of user info. They raise `AuthenticationFailed` if
the token is invalid or expired.
"""
import requests
from django.conf import settings
from google.oauth2 import id_token
from google.auth.transport import requests as google_requests
from rest_framework.exceptions import AuthenticationFailed


def verify_google_token(token: str) -> dict:
    """
    Verify a Google ID token and return normalized profile info:
    {provider_id, email, first_name, last_name, avatar_url}
    """
    try:
        idinfo = id_token.verify_oauth2_token(
            token, google_requests.Request(), settings.GOOGLE_OAUTH_CLIENT_ID
        )
    except ValueError as exc:
        raise AuthenticationFailed(f"Invalid Google token: {exc}")

    if idinfo.get("aud") != settings.GOOGLE_OAUTH_CLIENT_ID:
        raise AuthenticationFailed("Google token audience mismatch.")

    if not idinfo.get("email_verified", False):
        raise AuthenticationFailed("Google account email is not verified.")

    return {
        "provider_id": idinfo["sub"],
        "email": idinfo["email"],
        "first_name": idinfo.get("given_name", ""),
        "last_name": idinfo.get("family_name", ""),
        "avatar_url": idinfo.get("picture"),
    }


def verify_microsoft_token(token: str) -> dict:
    """
    Verify a Microsoft access token by calling the Microsoft Graph `/me`
    endpoint and return normalized profile info.
    """
    response = requests.get(
        "https://graph.microsoft.com/v1.0/me",
        headers={"Authorization": f"Bearer {token}"},
        timeout=10,
    )

    if response.status_code != 200:
        raise AuthenticationFailed("Invalid Microsoft access token.")

    data = response.json()
    email = data.get("mail") or data.get("userPrincipalName")
    if not email:
        raise AuthenticationFailed("Could not retrieve email from Microsoft account.")

    return {
        "provider_id": data["id"],
        "email": email,
        "first_name": data.get("givenName", ""),
        "last_name": data.get("surname", ""),
        "avatar_url": None,
    }


def get_or_create_social_user(provider: str, profile: dict):
    """
    Find an existing user by provider ID or email, or create a new one.
    `provider` is one of "google" / "microsoft".

    Returns a tuple of (user, created).
    """
    from django.contrib.auth import get_user_model
    from apps.accounts.models import AuthProvider

    User = get_user_model()
    id_field = f"{provider}_id"

    user = User.objects.filter(**{id_field: profile["provider_id"]}).first()
    if user:
        return user, False

    user = User.objects.filter(email__iexact=profile["email"]).first()
    if user:
        setattr(user, id_field, profile["provider_id"])
        user.is_email_verified = True
        user.save(update_fields=[id_field, "is_email_verified"])
        return user, False

    user = User.objects.create_user(
        email=profile["email"],
        password=None,
        first_name=profile.get("first_name", ""),
        last_name=profile.get("last_name", ""),
        avatar_url=profile.get("avatar_url"),
        auth_provider=AuthProvider.GOOGLE if provider == "google" else AuthProvider.MICROSOFT,
        is_email_verified=True,
        **{id_field: profile["provider_id"]},
    )
    user.set_unusable_password()
    user.save(update_fields=["password"])
    return user, True

from django.contrib.auth.base_user import BaseUserManager
from django.contrib.auth.models import AbstractUser
from django.db import models

from apps.core.models import TimeStampedModel


class AuthProvider(models.TextChoices):
    EMAIL = "email", "Email & Password"
    GOOGLE = "google", "Google"
    MICROSOFT = "microsoft", "Microsoft"


class UserManager(BaseUserManager):
    """Custom manager where email is the unique identifier instead of username."""

    use_in_migrations = True

    def _create_user(self, email, password, **extra_fields):
        if not email:
            raise ValueError("Users must have an email address")
        email = self.normalize_email(email)
        user = self.model(email=email, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_user(self, email, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", False)
        extra_fields.setdefault("is_superuser", False)
        return self._create_user(email, password, **extra_fields)

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)

        if extra_fields.get("is_staff") is not True:
            raise ValueError("Superuser must have is_staff=True.")
        if extra_fields.get("is_superuser") is not True:
            raise ValueError("Superuser must have is_superuser=True.")

        return self._create_user(email, password, **extra_fields)


class User(AbstractUser, TimeStampedModel):
    """
    Custom user model. Email is the unique identifier used for login.
    The inherited `username` field is disabled in favor of email.
    """

    username = None
    email = models.EmailField(unique=True)

    auth_provider = models.CharField(
        max_length=20, choices=AuthProvider.choices, default=AuthProvider.EMAIL
    )
    avatar_url = models.URLField(blank=True, null=True)
    is_email_verified = models.BooleanField(default=False)

    # Per-provider external account identifiers, used to look up an existing
    # account when a user signs in via OAuth.
    google_id = models.CharField(max_length=255, blank=True, null=True, unique=True)
    microsoft_id = models.CharField(max_length=255, blank=True, null=True, unique=True)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []

    objects = UserManager()

    def __str__(self):
        return self.email

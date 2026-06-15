from .base import *  # noqa
from decouple import config

DEBUG = True

# Allow sqlite fallback for quick local dev/testing without Postgres running
if config("USE_SQLITE", default=False, cast=bool):
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }

CORS_ALLOW_ALL_ORIGINS = True

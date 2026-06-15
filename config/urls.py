"""
URL configuration.

All REST APIs are versioned under /api/<version>/ (URL path versioning).
Introducing /api/v2/ in the future is done by adding a new
`config/urls_v2.py` (or similar) and including it below, without touching
the v1 routes — existing clients continue to work unchanged.
"""
from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView, SpectacularRedocView

from apps.core.views import health_check

urlpatterns = [
    path("admin/", admin.site.urls),
    path("health/", health_check, name="health-check"),

    # API v1
    path("api/v1/auth/", include("apps.accounts.urls")),
    path("api/v1/", include("apps.organizations.urls")),
    path("api/v1/", include("apps.subscriptions.urls")),

    # OpenAPI schema & docs (versioned, generated from the v1 routes above)
    path("api/v1/schema/", SpectacularAPIView.as_view(), name="schema-v1"),
    path("api/v1/docs/", SpectacularSwaggerView.as_view(url_name="schema-v1"), name="swagger-ui"),
    path("api/v1/redoc/", SpectacularRedocView.as_view(url_name="schema-v1"), name="redoc"),
]

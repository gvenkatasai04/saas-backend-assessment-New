# Multi-Tenant SaaS Backend

Backend for a multi-tenant SaaS platform built with **Django 6 / Django REST
Framework**, supporting Google OAuth, Microsoft OAuth and email/password
(JWT) authentication, organization-based collaboration, Stripe subscription
billing, and plan-based feature/usage access control.

## Tech Stack

- Python 3.11+, Django, Django REST Framework
- PostgreSQL
- JWT auth (`djangorestframework-simplejwt`)
- Stripe (subscriptions, checkout, billing portal, webhooks)
- drf-spectacular (OpenAPI/Swagger docs)
- Docker / docker-compose
- pytest + pytest-django + factory-boy

## Project Structure

```
config/                 Django project (settings split into base/development/production/test)
apps/
  core/                 Shared abstract models, permissions, exception handling
  accounts/             Custom user model, JWT + Google/Microsoft OAuth login
  organizations/        Organizations, memberships, invitations
  subscriptions/        Plans, subscriptions, Stripe integration, usage tracking
```

## Getting Started

### 1. Environment

```bash
cp .env.example .env
# edit .env and fill in SECRET_KEY, Stripe keys, OAuth client IDs, etc.
```

### 2a. Run with Docker (recommended)

```bash
docker compose up --build
```

This starts PostgreSQL and the Django app (migrations + `collectstatic` run
automatically). The API is available at `http://localhost:8000/`.

### 2b. Run locally without Docker

```bash
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt

# Quick start without Postgres (sqlite):
export USE_SQLITE=True

python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

## API Documentation

All endpoints are versioned under `/api/v1/`.

- Swagger UI: `/api/v1/docs/`
- ReDoc: `/api/v1/redoc/`
- Raw OpenAPI schema: `/api/v1/schema/`

Future API versions can be added as `/api/v2/...` by introducing a new set
of urlpatterns without modifying the existing `/api/v1/` routes, so existing
clients continue to work unchanged.

## Authentication

| Endpoint | Description |
|---|---|
| `POST /api/v1/auth/register/` | Register with email & password |
| `POST /api/v1/auth/login/` | Login with email & password (returns JWT pair) |
| `POST /api/v1/auth/login/google/` | Exchange a Google ID token for JWTs |
| `POST /api/v1/auth/login/microsoft/` | Exchange a Microsoft Graph access token for JWTs |
| `POST /api/v1/auth/token/refresh/` | Refresh an access token |
| `POST /api/v1/auth/token/blacklist/` | Revoke a refresh token (logout) |
| `GET/PATCH /api/v1/auth/me/` | View/update the current user's profile |
| `POST /api/v1/auth/change-password/` | Change password |

Authenticated requests use `Authorization: Bearer <access_token>`.

### OAuth flow

For Google/Microsoft, the **frontend** performs the OAuth sign-in (Google
Identity Services / MSAL) and sends the resulting ID/access token to the
backend, which verifies it server-side and returns platform JWTs. New users
are auto-created on first login.

## Organizations

| Endpoint | Description |
|---|---|
| `GET/POST /api/v1/organizations/` | List orgs you belong to / create a new org (you become owner) |
| `GET/PATCH/DELETE /api/v1/organizations/{id}/` | Org detail (admin/owner for write) |
| `GET /api/v1/organizations/{id}/members/` | List members |
| `PATCH/DELETE /api/v1/organizations/{id}/members/{id}/` | Update role / remove member (admin only) |
| `GET/POST /api/v1/organizations/{id}/invitations/` | List/create invitations (admin only) |
| `DELETE /api/v1/organizations/{id}/invitations/{id}/` | Revoke invitation |
| `POST /api/v1/invitations/accept/` | Accept an invitation by token |

Roles: `owner`, `admin`, `member`. Owners/admins can manage members,
invitations, and billing.

## Subscriptions & Billing (Stripe)

| Endpoint | Description |
|---|---|
| `GET /api/v1/plans/` | Public list of active plans |
| `GET /api/v1/organizations/{id}/billing/subscription/` | Current subscription |
| `POST /api/v1/organizations/{id}/billing/checkout-session/` | Create a Stripe Checkout session (admin) |
| `POST /api/v1/organizations/{id}/billing/portal/` | Create a Stripe Billing Portal session (admin) |
| `POST /api/v1/organizations/{id}/billing/cancel/` | Cancel subscription (admin) |
| `GET/POST /api/v1/organizations/{id}/billing/usage/` | Usage summary / record usage |
| `POST /api/v1/webhooks/stripe/` | Stripe webhook receiver |

### Webhook setup

Point a Stripe webhook endpoint at `/api/v1/webhooks/stripe/` and set
`STRIPE_WEBHOOK_SECRET` accordingly. Handled events:

- `checkout.session.completed`
- `customer.subscription.created` / `.updated` / `.deleted`
- `invoice.payment_failed`

Events are deduplicated via the `StripeEvent` model so retries are safe.

## Feature Access Control

Each `Plan` defines:

- `features`: list of feature keys included in the plan (e.g.
  `["advanced_reports", "api_access"]`)
- `usage_limits`: dict of per-feature usage caps for the current billing
  period (e.g. `{"api_calls": 10000}`)

The `HasFeatureAccess` permission (see `apps/core/permissions.py`) checks,
in order:

1. The organization has an active subscription.
2. The plan includes the requested feature.
3. The organization hasn't exceeded its usage limit for that feature.

`apps/subscriptions/views.PremiumFeatureExampleView` demonstrates this on
`GET /api/v1/organizations/{id}/premium/example-report/`.

## Running Tests

```bash
pytest
```

Tests run against an in-memory-friendly SQLite database (`config.settings.test`)
and mock all outbound Stripe/OAuth calls, so no external services are
required.

## Database Schema (high level)

- **User** (custom, email-based login; `auth_provider`, `google_id`, `microsoft_id`)
- **Organization** — has one `owner`, many `memberships`
- **OrganizationMembership** — user ↔ organization, with `role`
- **OrganizationInvitation** — pending email invites with role + token
- **Plan** — Stripe product/price mirror, `features`, `usage_limits`
- **Subscription** — one-to-one with Organization, synced from Stripe
- **UsageRecord** — per-organization, per-feature usage events
- **StripeEvent** — processed webhook event IDs (idempotency)

Migrations live under each app's `migrations/` directory.

## Environment Variables

See `.env.example` for the full list, including database credentials,
JWT lifetimes, OAuth client IDs/secrets, and Stripe keys.

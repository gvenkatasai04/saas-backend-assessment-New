from unittest.mock import MagicMock, patch

import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from apps.core.factories import OrganizationFactory, PlanFactory, SubscriptionFactory, UserFactory
from apps.organizations.models import MembershipRole, OrganizationMembership
from apps.subscriptions.models import SubscriptionStatus, UsageRecord

pytestmark = pytest.mark.django_db


@pytest.fixture
def client():
    return APIClient()


def test_plan_list_is_public(client):
    PlanFactory(name="Starter", slug="starter")
    PlanFactory(name="Pro", slug="pro")

    response = client.get(reverse("subscriptions:plan-list"))

    assert response.status_code == status.HTTP_200_OK
    assert response.data["count"] == 2


def test_subscription_detail_requires_membership(client):
    org = OrganizationFactory()
    SubscriptionFactory(organization=org)
    outsider = UserFactory()
    client.force_authenticate(user=outsider)

    response = client.get(
        reverse("subscriptions:subscription-detail", args=[org.id])
    )

    assert response.status_code == status.HTTP_403_FORBIDDEN


def test_subscription_detail_for_member(client):
    org = OrganizationFactory()
    subscription = SubscriptionFactory(organization=org, status=SubscriptionStatus.ACTIVE)
    client.force_authenticate(user=org.owner)

    response = client.get(reverse("subscriptions:subscription-detail", args=[org.id]))

    assert response.status_code == status.HTTP_200_OK
    assert response.data["status"] == "active"
    assert response.data["is_active"] is True
    assert response.data["plan"]["slug"] == subscription.plan.slug


@patch("apps.subscriptions.views.stripe_service.create_checkout_session")
def test_create_checkout_session_requires_admin(mock_checkout, client):
    org = OrganizationFactory()
    plan = PlanFactory(slug="pro-plan")
    member = UserFactory()
    OrganizationMembership.objects.create(organization=org, user=member, role=MembershipRole.MEMBER)
    client.force_authenticate(user=member)

    response = client.post(
        reverse("subscriptions:checkout-session", args=[org.id]),
        {
            "plan_slug": plan.slug,
            "success_url": "https://app.example.com/success",
            "cancel_url": "https://app.example.com/cancel",
        },
        format="json",
    )

    assert response.status_code == status.HTTP_403_FORBIDDEN
    mock_checkout.assert_not_called()


@patch("apps.subscriptions.views.stripe_service.create_checkout_session")
def test_create_checkout_session_for_admin(mock_checkout, client):
    org = OrganizationFactory()
    plan = PlanFactory(slug="pro-plan-2")
    mock_checkout.return_value = {"url": "https://checkout.stripe.com/session/abc", "id": "cs_test_123"}

    client.force_authenticate(user=org.owner)
    response = client.post(
        reverse("subscriptions:checkout-session", args=[org.id]),
        {
            "plan_slug": plan.slug,
            "success_url": "https://app.example.com/success",
            "cancel_url": "https://app.example.com/cancel",
        },
        format="json",
    )

    assert response.status_code == status.HTTP_200_OK
    assert response.data["checkout_url"] == "https://checkout.stripe.com/session/abc"
    mock_checkout.assert_called_once()


def test_premium_feature_blocked_without_subscription(client):
    org = OrganizationFactory()
    client.force_authenticate(user=org.owner)

    response = client.get(reverse("subscriptions:premium-example", args=[org.id]))

    assert response.status_code == status.HTTP_403_FORBIDDEN


def test_premium_feature_blocked_when_plan_lacks_feature(client):
    org = OrganizationFactory()
    plan = PlanFactory(slug="basic", features=[], usage_limits={})
    SubscriptionFactory(organization=org, plan=plan, status=SubscriptionStatus.ACTIVE)
    client.force_authenticate(user=org.owner)

    response = client.get(reverse("subscriptions:premium-example", args=[org.id]))

    assert response.status_code == status.HTTP_403_FORBIDDEN
    assert "advanced_reports" in response.data["message"]


def test_premium_feature_allowed_within_usage_limit(client):
    org = OrganizationFactory()
    plan = PlanFactory(
        slug="pro-feature-plan",
        features=["advanced_reports"],
        usage_limits={"advanced_reports": 2},
    )
    SubscriptionFactory(organization=org, plan=plan, status=SubscriptionStatus.ACTIVE)
    client.force_authenticate(user=org.owner)

    url = reverse("subscriptions:premium-example", args=[org.id])

    first = client.get(url)
    second = client.get(url)
    assert first.status_code == status.HTTP_200_OK
    assert second.status_code == status.HTTP_200_OK

    # Third request exceeds the usage limit of 2
    third = client.get(url)
    assert third.status_code == status.HTTP_403_FORBIDDEN
    assert "Usage limit exceeded" in third.data["message"]


def test_premium_feature_blocked_for_inactive_subscription(client):
    org = OrganizationFactory()
    plan = PlanFactory(
        slug="lapsed-plan",
        features=["advanced_reports"],
        usage_limits={"advanced_reports": 10},
    )
    SubscriptionFactory(
        organization=org,
        plan=plan,
        status=SubscriptionStatus.CANCELED,
    )
    client.force_authenticate(user=org.owner)

    response = client.get(reverse("subscriptions:premium-example", args=[org.id]))

    assert response.status_code == status.HTTP_403_FORBIDDEN


def test_usage_summary_endpoint(client):
    org = OrganizationFactory()
    plan = PlanFactory(slug="usage-plan", usage_limits={"api_calls": 100})
    SubscriptionFactory(organization=org, plan=plan, status=SubscriptionStatus.ACTIVE)
    UsageRecord.objects.create(organization=org, feature_key="api_calls", quantity=30)

    client.force_authenticate(user=org.owner)
    response = client.get(reverse("subscriptions:usage", args=[org.id]))

    assert response.status_code == status.HTTP_200_OK
    item = next(i for i in response.data if i["feature_key"] == "api_calls")
    assert item["used"] == 30
    assert item["limit"] == 100
    assert item["remaining"] == 70


@patch("apps.subscriptions.views.stripe_service.cancel_subscription")
def test_cancel_subscription(mock_cancel, client):
    org = OrganizationFactory()
    subscription = SubscriptionFactory(organization=org, status=SubscriptionStatus.ACTIVE)
    mock_cancel.return_value = subscription

    client.force_authenticate(user=org.owner)
    response = client.post(reverse("subscriptions:cancel-subscription", args=[org.id]), {}, format="json")

    assert response.status_code == status.HTTP_200_OK
    mock_cancel.assert_called_once()


@patch("apps.subscriptions.stripe_service.stripe.Webhook.construct_event")
def test_stripe_webhook_processes_subscription_update(mock_construct, client):
    org = OrganizationFactory()
    plan = PlanFactory(slug="webhook-plan", stripe_price_id="price_123")

    event = {
        "id": "evt_123",
        "type": "customer.subscription.updated",
        "data": {
            "object": {
                "id": "sub_123",
                "customer": "cus_123",
                "status": "active",
                "cancel_at_period_end": False,
                "current_period_start": int(timezone.now().timestamp()),
                "current_period_end": int(timezone.now().timestamp()) + 2592000,
                "items": {"data": [{"price": {"id": "price_123"}}]},
                "metadata": {"organization_id": str(org.id)},
            }
        },
    }
    mock_construct.return_value = event

    response = client.post(
        reverse("subscriptions:stripe-webhook"),
        data="{}",
        content_type="application/json",
        HTTP_STRIPE_SIGNATURE="dummy",
    )

    assert response.status_code == status.HTTP_200_OK
    org.refresh_from_db()
    assert org.subscription.status == "active"
    assert org.subscription.plan == plan


@patch("apps.subscriptions.stripe_service.stripe.Webhook.construct_event")
def test_stripe_webhook_is_idempotent(mock_construct, client):
    org = OrganizationFactory()
    PlanFactory(slug="webhook-plan-2", stripe_price_id="price_456")

    event = {
        "id": "evt_456",
        "type": "customer.subscription.updated",
        "data": {
            "object": {
                "id": "sub_456",
                "customer": "cus_456",
                "status": "active",
                "cancel_at_period_end": False,
                "current_period_start": int(timezone.now().timestamp()),
                "current_period_end": int(timezone.now().timestamp()) + 2592000,
                "items": {"data": [{"price": {"id": "price_456"}}]},
                "metadata": {"organization_id": str(org.id)},
            }
        },
    }
    mock_construct.return_value = event

    url = reverse("subscriptions:stripe-webhook")
    client.post(url, data="{}", content_type="application/json", HTTP_STRIPE_SIGNATURE="dummy")
    response = client.post(url, data="{}", content_type="application/json", HTTP_STRIPE_SIGNATURE="dummy")

    assert response.status_code == status.HTTP_200_OK
    from apps.subscriptions.models import StripeEvent
    assert StripeEvent.objects.filter(event_id="evt_456").count() == 1

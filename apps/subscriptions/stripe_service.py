"""
Thin wrapper around the Stripe SDK for subscription/billing operations.

All Stripe API calls are isolated here so the rest of the codebase (views,
webhook handler, tests) can mock this module easily.
"""
import stripe
from django.conf import settings
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from datetime import timezone as dt_timezone

from .models import Plan, Subscription, SubscriptionStatus, StripeEvent

stripe.api_key = settings.STRIPE_SECRET_KEY


def get_or_create_stripe_customer(organization) -> str:
    """Return the Stripe Customer ID for an organization, creating one if needed."""
    subscription = getattr(organization, "subscription", None)
    if subscription and subscription.stripe_customer_id:
        return subscription.stripe_customer_id

    customer = stripe.Customer.create(
        name=organization.name,
        email=organization.owner.email,
        metadata={"organization_id": str(organization.id)},
    )
    return customer["id"]


def create_checkout_session(organization, plan: Plan, success_url: str, cancel_url: str):
    """Create a Stripe Checkout session for an organization to subscribe to a plan."""
    customer_id = get_or_create_stripe_customer(organization)

    session = stripe.checkout.Session.create(
        customer=customer_id,
        mode="subscription",
        line_items=[{"price": plan.stripe_price_id, "quantity": 1}],
        success_url=success_url,
        cancel_url=cancel_url,
        metadata={"organization_id": str(organization.id), "plan_id": str(plan.id)},
        subscription_data={"metadata": {"organization_id": str(organization.id)}},
    )
    return session


def create_billing_portal_session(organization, return_url: str):
    """Create a Stripe Billing Portal session so the org owner can manage billing."""
    subscription = getattr(organization, "subscription", None)
    if not subscription or not subscription.stripe_customer_id:
        raise ValueError("Organization has no Stripe customer on record.")

    session = stripe.billing_portal.Session.create(
        customer=subscription.stripe_customer_id,
        return_url=return_url,
    )
    return session


def cancel_subscription(organization, at_period_end: bool = True):
    """Cancel an organization's subscription, optionally at period end."""
    subscription = organization.subscription
    if not subscription.stripe_subscription_id:
        raise ValueError("Organization has no active Stripe subscription.")

    stripe.Subscription.modify(
        subscription.stripe_subscription_id,
        cancel_at_period_end=at_period_end,
    )
    subscription.cancel_at_period_end = at_period_end
    if not at_period_end:
        subscription.status = SubscriptionStatus.CANCELED
    subscription.save(update_fields=["cancel_at_period_end", "status", "updated_at"])
    return subscription


def construct_event(payload: bytes, sig_header: str):
    """Verify and construct a Stripe webhook event from the raw request body."""
    return stripe.Webhook.construct_event(
        payload, sig_header, settings.STRIPE_WEBHOOK_SECRET
    )


def _sync_subscription_from_stripe_object(organization, stripe_sub: dict):
    """Create/update the local Subscription row from a Stripe Subscription object."""
    price_id = stripe_sub["items"]["data"][0]["price"]["id"]
    plan = Plan.objects.filter(stripe_price_id=price_id).first()
    if plan is None:
        raise ValueError(f"No local Plan configured for Stripe price '{price_id}'.")

    defaults = {
        "plan": plan,
        "stripe_customer_id": stripe_sub["customer"],
        "stripe_subscription_id": stripe_sub["id"],
        "status": stripe_sub["status"],
        "cancel_at_period_end": stripe_sub.get("cancel_at_period_end", False),
    }

    period_start = stripe_sub.get("current_period_start")
    period_end = stripe_sub.get("current_period_end")
    if period_start:
        defaults["current_period_start"] = timezone.datetime.fromtimestamp(
            period_start, tz=dt_timezone.utc
        )
    if period_end:
        defaults["current_period_end"] = timezone.datetime.fromtimestamp(
            period_end, tz=dt_timezone.utc
        )

    subscription, _ = Subscription.objects.update_or_create(
        organization=organization, defaults=defaults
    )
    return subscription


def handle_webhook_event(event):
    """
    Process a verified Stripe event. Returns True if the event was new and
    processed, False if it was a duplicate (already-seen event ID).
    """
    from apps.organizations.models import Organization

    event_id = event["id"]
    if StripeEvent.objects.filter(event_id=event_id).exists():
        return False

    StripeEvent.objects.create(event_id=event_id, event_type=event["type"], payload=dict(event))

    data_object = event["data"]["object"]
    event_type = event["type"]

    if event_type in (
        "customer.subscription.created",
        "customer.subscription.updated",
        "customer.subscription.deleted",
    ):
        org_id = (data_object.get("metadata") or {}).get("organization_id")
        if not org_id:
            return True
        organization = Organization.objects.filter(id=org_id).first()
        if not organization:
            return True

        if event_type == "customer.subscription.deleted":
            subscription = getattr(organization, "subscription", None)
            if subscription:
                subscription.status = SubscriptionStatus.CANCELED
                subscription.save(update_fields=["status", "updated_at"])
        else:
            _sync_subscription_from_stripe_object(organization, data_object)

    elif event_type == "checkout.session.completed":
        org_id = (data_object.get("metadata") or {}).get("organization_id")
        stripe_subscription_id = data_object.get("subscription")
        if org_id and stripe_subscription_id:
            organization = Organization.objects.filter(id=org_id).first()
            if organization:
                stripe_sub = stripe.Subscription.retrieve(stripe_subscription_id)
                _sync_subscription_from_stripe_object(organization, stripe_sub)

    elif event_type == "invoice.payment_failed":
        stripe_subscription_id = data_object.get("subscription")
        if stripe_subscription_id:
            subscription = Subscription.objects.filter(
                stripe_subscription_id=stripe_subscription_id
            ).first()
            if subscription:
                subscription.status = SubscriptionStatus.PAST_DUE
                subscription.save(update_fields=["status", "updated_at"])

    return True

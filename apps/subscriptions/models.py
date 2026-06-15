import uuid

from django.db import models
from django.utils import timezone

from apps.core.models import TimeStampedModel
from apps.organizations.models import Organization


class Plan(TimeStampedModel):
    """A subscribable plan, mirroring a Stripe Product/Price."""

    class Interval(models.TextChoices):
        MONTHLY = "month", "Monthly"
        YEARLY = "year", "Yearly"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=100, unique=True)
    slug = models.SlugField(max_length=100, unique=True)
    description = models.TextField(blank=True)

    stripe_product_id = models.CharField(max_length=255, blank=True)
    stripe_price_id = models.CharField(max_length=255, blank=True, unique=True, null=True)

    price_cents = models.PositiveIntegerField(default=0)
    currency = models.CharField(max_length=3, default="usd")
    interval = models.CharField(max_length=10, choices=Interval.choices, default=Interval.MONTHLY)

    # e.g. ["api_access", "advanced_reports", "priority_support"]
    features = models.JSONField(default=list, blank=True)

    # e.g. {"api_calls": 10000, "seats": 5, "projects": 10}
    usage_limits = models.JSONField(default=dict, blank=True)

    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["price_cents"]

    def __str__(self):
        return self.name

    def has_feature(self, feature_key: str) -> bool:
        return feature_key in (self.features or [])

    def get_limit(self, feature_key: str):
        """Returns the usage limit for a feature, or None if unlimited/not defined."""
        return (self.usage_limits or {}).get(feature_key)


class SubscriptionStatus(models.TextChoices):
    INCOMPLETE = "incomplete", "Incomplete"
    TRIALING = "trialing", "Trialing"
    ACTIVE = "active", "Active"
    PAST_DUE = "past_due", "Past Due"
    CANCELED = "canceled", "Canceled"
    UNPAID = "unpaid", "Unpaid"


ACTIVE_STATUSES = {SubscriptionStatus.ACTIVE, SubscriptionStatus.TRIALING}


class Subscription(TimeStampedModel):
    """An organization's subscription to a Plan, synced with Stripe."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.OneToOneField(
        Organization, on_delete=models.CASCADE, related_name="subscription"
    )
    plan = models.ForeignKey(Plan, on_delete=models.PROTECT, related_name="subscriptions")

    stripe_customer_id = models.CharField(max_length=255, blank=True, null=True)
    stripe_subscription_id = models.CharField(max_length=255, blank=True, null=True, unique=True)

    status = models.CharField(
        max_length=20, choices=SubscriptionStatus.choices, default=SubscriptionStatus.INCOMPLETE
    )
    current_period_start = models.DateTimeField(null=True, blank=True)
    current_period_end = models.DateTimeField(null=True, blank=True)
    cancel_at_period_end = models.BooleanField(default=False)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.organization.name} -> {self.plan.name} ({self.status})"

    @property
    def is_active(self) -> bool:
        if self.status not in ACTIVE_STATUSES:
            return False
        if self.current_period_end and self.current_period_end < timezone.now():
            return False
        return True

    def has_exceeded_usage(self, feature_key: str) -> bool:
        limit = self.plan.get_limit(feature_key)
        if limit is None:
            return False  # No defined limit == unlimited
        current_usage = UsageRecord.current_period_total(self.organization, feature_key)
        return current_usage >= limit

    def remaining_usage(self, feature_key: str):
        limit = self.plan.get_limit(feature_key)
        if limit is None:
            return None
        current_usage = UsageRecord.current_period_total(self.organization, feature_key)
        return max(limit - current_usage, 0)


class UsageRecord(TimeStampedModel):
    """Tracks consumption of a metered/limited feature by an organization."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        Organization, on_delete=models.CASCADE, related_name="usage_records"
    )
    feature_key = models.CharField(max_length=100)
    quantity = models.PositiveIntegerField(default=1)
    recorded_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-recorded_at"]
        indexes = [models.Index(fields=["organization", "feature_key", "recorded_at"])]

    def __str__(self):
        return f"{self.organization.name}: {self.feature_key} +{self.quantity}"

    @classmethod
    def current_period_total(cls, organization: Organization, feature_key: str) -> int:
        """
        Sum usage for the feature within the organization's current billing
        period (falls back to the calendar month if no subscription/period
        is set, e.g. for free-tier orgs).
        """
        subscription = getattr(organization, "subscription", None)
        if subscription and subscription.current_period_start:
            period_start = subscription.current_period_start
        else:
            now = timezone.now()
            period_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

        total = cls.objects.filter(
            organization=organization,
            feature_key=feature_key,
            recorded_at__gte=period_start,
        ).aggregate(total=models.Sum("quantity"))["total"]
        return total or 0


class StripeEvent(TimeStampedModel):
    """Records processed Stripe webhook event IDs to guarantee idempotency."""

    event_id = models.CharField(max_length=255, unique=True)
    event_type = models.CharField(max_length=100)
    payload = models.JSONField()

    def __str__(self):
        return f"{self.event_type} ({self.event_id})"

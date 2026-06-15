from rest_framework import serializers

from .models import Plan, Subscription, UsageRecord


class PlanSerializer(serializers.ModelSerializer):
    class Meta:
        model = Plan
        fields = (
            "id",
            "name",
            "slug",
            "description",
            "price_cents",
            "currency",
            "interval",
            "features",
            "usage_limits",
        )


class SubscriptionSerializer(serializers.ModelSerializer):
    plan = PlanSerializer(read_only=True)
    is_active = serializers.BooleanField(read_only=True)

    class Meta:
        model = Subscription
        fields = (
            "id",
            "plan",
            "status",
            "is_active",
            "current_period_start",
            "current_period_end",
            "cancel_at_period_end",
        )


class CreateCheckoutSessionSerializer(serializers.Serializer):
    plan_slug = serializers.SlugField()
    success_url = serializers.URLField()
    cancel_url = serializers.URLField()

    def validate_plan_slug(self, value):
        try:
            return Plan.objects.get(slug=value, is_active=True)
        except Plan.DoesNotExist:
            raise serializers.ValidationError("Unknown or inactive plan.")


class BillingPortalSerializer(serializers.Serializer):
    return_url = serializers.URLField()


class UsageRecordSerializer(serializers.ModelSerializer):
    class Meta:
        model = UsageRecord
        fields = ("id", "feature_key", "quantity", "recorded_at")
        read_only_fields = ("id", "recorded_at")


class FeatureUsageSummarySerializer(serializers.Serializer):
    feature_key = serializers.CharField()
    used = serializers.IntegerField()
    limit = serializers.IntegerField(allow_null=True)
    remaining = serializers.IntegerField(allow_null=True)

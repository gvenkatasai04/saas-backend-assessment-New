from django.contrib import admin

from .models import Plan, StripeEvent, Subscription, UsageRecord


@admin.register(Plan)
class PlanAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "price_cents", "currency", "interval", "is_active")
    list_filter = ("interval", "is_active")
    prepopulated_fields = {"slug": ("name",)}


@admin.register(Subscription)
class SubscriptionAdmin(admin.ModelAdmin):
    list_display = ("organization", "plan", "status", "current_period_end", "cancel_at_period_end")
    list_filter = ("status", "plan")
    search_fields = ("organization__name", "stripe_customer_id", "stripe_subscription_id")


@admin.register(UsageRecord)
class UsageRecordAdmin(admin.ModelAdmin):
    list_display = ("organization", "feature_key", "quantity", "recorded_at")
    list_filter = ("feature_key",)
    search_fields = ("organization__name",)


@admin.register(StripeEvent)
class StripeEventAdmin(admin.ModelAdmin):
    list_display = ("event_type", "event_id", "created_at")
    list_filter = ("event_type",)
    readonly_fields = ("event_id", "event_type", "payload", "created_at", "updated_at")

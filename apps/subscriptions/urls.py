from django.urls import path

from . import views

app_name = "subscriptions"

urlpatterns = [
    path("plans/", views.PlanListView.as_view(), name="plan-list"),
    path("webhooks/stripe/", views.StripeWebhookView.as_view(), name="stripe-webhook"),

    # Organization-scoped billing endpoints
    path(
        "organizations/<uuid:organization_id>/billing/subscription/",
        views.SubscriptionDetailView.as_view(),
        name="subscription-detail",
    ),
    path(
        "organizations/<uuid:organization_id>/billing/checkout-session/",
        views.CreateCheckoutSessionView.as_view(),
        name="checkout-session",
    ),
    path(
        "organizations/<uuid:organization_id>/billing/portal/",
        views.BillingPortalView.as_view(),
        name="billing-portal",
    ),
    path(
        "organizations/<uuid:organization_id>/billing/cancel/",
        views.CancelSubscriptionView.as_view(),
        name="cancel-subscription",
    ),
    path(
        "organizations/<uuid:organization_id>/billing/usage/",
        views.UsageView.as_view(),
        name="usage",
    ),
    path(
        "organizations/<uuid:organization_id>/premium/example-report/",
        views.PremiumFeatureExampleView.as_view(),
        name="premium-example",
    ),
]

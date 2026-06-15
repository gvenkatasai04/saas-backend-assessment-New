from django.shortcuts import get_object_or_404
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
from drf_spectacular.utils import extend_schema
from drf_spectacular.types import OpenApiTypes
from rest_framework import generics, permissions, status, views
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from apps.core.permissions import HasFeatureAccess, IsOrganizationAdmin, IsOrganizationMember
from apps.organizations.models import Organization

from . import stripe_service
from .models import Plan, Subscription, UsageRecord
from .serializers import (
    BillingPortalSerializer,
    CreateCheckoutSessionSerializer,
    FeatureUsageSummarySerializer,
    PlanSerializer,
    SubscriptionSerializer,
    UsageRecordSerializer,
)


class PlanListView(generics.ListAPIView):
    """Public list of active subscription plans."""

    queryset = Plan.objects.filter(is_active=True)
    serializer_class = PlanSerializer
    permission_classes = [permissions.AllowAny]


class OrganizationBillingMixin:
    """Resolves the organization from the URL and checks membership."""

    permission_classes = [permissions.IsAuthenticated, IsOrganizationMember]

    def get_organization(self):
        if not hasattr(self, "_organization"):
            self._organization = get_object_or_404(Organization, id=self.kwargs["organization_id"])
        return self._organization


class SubscriptionDetailView(OrganizationBillingMixin, generics.RetrieveAPIView):
    """The organization's current subscription."""

    serializer_class = SubscriptionSerializer

    def get_object(self):
        organization = self.get_organization()
        subscription = getattr(organization, "subscription", None)
        if subscription is None:
            from rest_framework.exceptions import NotFound

            raise NotFound("This organization has no subscription yet.")
        return subscription


class CreateCheckoutSessionView(OrganizationBillingMixin, views.APIView):
    """Start a Stripe Checkout session to subscribe the organization to a plan."""

    permission_classes = [permissions.IsAuthenticated, IsOrganizationAdmin]

    @extend_schema(request=CreateCheckoutSessionSerializer, responses={200: OpenApiTypes.OBJECT})
    def post(self, request, organization_id):
        serializer = CreateCheckoutSessionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        organization = self.get_organization()
        plan = serializer.validated_data["plan_slug"]

        session = stripe_service.create_checkout_session(
            organization=organization,
            plan=plan,
            success_url=serializer.validated_data["success_url"],
            cancel_url=serializer.validated_data["cancel_url"],
        )
        return Response({"checkout_url": session["url"], "session_id": session["id"]})


class BillingPortalView(OrganizationBillingMixin, views.APIView):
    """Create a Stripe Billing Portal session for managing payment methods/invoices."""

    permission_classes = [permissions.IsAuthenticated, IsOrganizationAdmin]

    @extend_schema(request=BillingPortalSerializer, responses={200: OpenApiTypes.OBJECT})
    def post(self, request, organization_id):
        serializer = BillingPortalSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        organization = self.get_organization()
        try:
            session = stripe_service.create_billing_portal_session(
                organization, serializer.validated_data["return_url"]
            )
        except ValueError as exc:
            raise ValidationError(str(exc))

        return Response({"portal_url": session["url"]})


class CancelSubscriptionView(OrganizationBillingMixin, views.APIView):
    """Cancel the organization's subscription (defaults to end of billing period)."""

    permission_classes = [permissions.IsAuthenticated, IsOrganizationAdmin]

    @extend_schema(request=None, responses={200: SubscriptionSerializer})
    def post(self, request, organization_id):
        organization = self.get_organization()
        if not hasattr(organization, "subscription"):
            raise ValidationError("This organization has no active subscription.")

        at_period_end = request.data.get("at_period_end", True)
        try:
            subscription = stripe_service.cancel_subscription(organization, at_period_end=bool(at_period_end))
        except ValueError as exc:
            raise ValidationError(str(exc))

        return Response(SubscriptionSerializer(subscription).data)


class UsageView(OrganizationBillingMixin, views.APIView):
    """
    GET: usage summary (used / limit / remaining) for every metered feature
         in the organization's plan.
    POST: record usage of a feature (e.g. an internal service reporting an API call).
    """

    @extend_schema(responses={200: FeatureUsageSummarySerializer(many=True)})
    def get(self, request, organization_id):
        organization = self.get_organization()
        subscription = getattr(organization, "subscription", None)

        if subscription is None:
            return Response([])

        summaries = []
        for feature_key, limit in (subscription.plan.usage_limits or {}).items():
            used = UsageRecord.current_period_total(organization, feature_key)
            remaining = max(limit - used, 0) if limit is not None else None
            summaries.append(
                {"feature_key": feature_key, "used": used, "limit": limit, "remaining": remaining}
            )

        return Response(FeatureUsageSummarySerializer(summaries, many=True).data)

    @extend_schema(request=UsageRecordSerializer, responses={201: UsageRecordSerializer})
    def post(self, request, organization_id):
        organization = self.get_organization()
        serializer = UsageRecordSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        record = UsageRecord.objects.create(organization=organization, **serializer.validated_data)
        return Response(UsageRecordSerializer(record).data, status=status.HTTP_201_CREATED)


class PremiumFeatureExampleView(OrganizationBillingMixin, views.APIView):
    """
    Example endpoint demonstrating feature-gated access. Requires the
    organization's plan to include the 'advanced_reports' feature and to be
    within its usage limit for that feature.
    """

    permission_classes = [permissions.IsAuthenticated, IsOrganizationMember, HasFeatureAccess]
    required_feature = "advanced_reports"

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request, organization_id):
        organization = self.get_organization()
        UsageRecord.objects.create(
            organization=organization, feature_key=self.required_feature, quantity=1
        )
        return Response({"detail": "Here is your advanced report."})


@method_decorator(csrf_exempt, name="dispatch")
class StripeWebhookView(views.APIView):
    """Receives and processes Stripe webhook events."""

    permission_classes = [permissions.AllowAny]
    authentication_classes = []

    @extend_schema(request=None, responses={200: OpenApiTypes.OBJECT}, exclude=False)
    def post(self, request):
        payload = request.body
        sig_header = request.META.get("HTTP_STRIPE_SIGNATURE", "")

        try:
            event = stripe_service.construct_event(payload, sig_header)
        except (ValueError, Exception) as exc:  # noqa: BLE001 - stripe raises various error types
            return Response({"detail": f"Invalid webhook payload: {exc}"}, status=status.HTTP_400_BAD_REQUEST)

        stripe_service.handle_webhook_event(event)
        return Response({"received": True})

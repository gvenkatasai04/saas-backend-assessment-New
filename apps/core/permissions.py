"""
Reusable DRF permission classes for multi-tenant access control.

These permissions assume the view exposes the target organization via
`get_organization()` (see apps.core.views.OrganizationScopedMixin) or that
the object itself has an `organization` attribute.
"""
from rest_framework import permissions


def _get_organization(view, obj=None):
    if obj is not None:
        return getattr(obj, "organization", obj)
    if hasattr(view, "get_organization"):
        return view.get_organization()
    return None


class IsOrganizationMember(permissions.BasePermission):
    """Allows access only to users who belong to the target organization."""

    message = "You are not a member of this organization."

    def has_permission(self, request, view):
        organization = _get_organization(view)
        if organization is None:
            return True  # Defer to object-level check
        return organization.memberships.filter(user=request.user, is_active=True).exists()

    def has_object_permission(self, request, view, obj):
        organization = _get_organization(view, obj)
        if organization is None:
            return False
        return organization.memberships.filter(user=request.user, is_active=True).exists()


class IsOrganizationAdmin(permissions.BasePermission):
    """Allows access only to organization owners/admins."""

    message = "You must be an organization admin to perform this action."

    def has_permission(self, request, view):
        organization = _get_organization(view)
        if organization is None:
            return True
        return organization.memberships.filter(
            user=request.user, is_active=True, role__in=["owner", "admin"]
        ).exists()

    def has_object_permission(self, request, view, obj):
        organization = _get_organization(view, obj)
        if organization is None:
            return False
        return organization.memberships.filter(
            user=request.user, is_active=True, role__in=["owner", "admin"]
        ).exists()


class HasActiveSubscription(permissions.BasePermission):
    """Allows access only if the organization has an active subscription."""

    message = "This organization does not have an active subscription."

    def has_permission(self, request, view):
        organization = _get_organization(view)
        if organization is None:
            return True
        subscription = getattr(organization, "subscription", None)
        return bool(subscription and subscription.is_active)


class HasFeatureAccess(permissions.BasePermission):
    """
    Allows access only if:
      - the organization has an active subscription,
      - the requested feature is included in the subscribed plan, and
      - the organization has not exceeded its usage limit for that feature.

    The required feature key must be set as `required_feature` on the view.
    """

    message = "Your current plan does not include access to this feature."

    def has_permission(self, request, view):
        organization = _get_organization(view)
        feature_key = getattr(view, "required_feature", None)
        if organization is None or feature_key is None:
            return True

        subscription = getattr(organization, "subscription", None)
        if not subscription or not subscription.is_active:
            self.message = "This organization does not have an active subscription."
            return False

        if not subscription.plan.has_feature(feature_key):
            self.message = f"Your current plan does not include the '{feature_key}' feature."
            return False

        if subscription.has_exceeded_usage(feature_key):
            self.message = f"Usage limit exceeded for the '{feature_key}' feature."
            return False

        return True

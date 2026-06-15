from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from drf_spectacular.types import OpenApiTypes
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response


class OrganizationScopedMixin:
    """
    Mixin for views/viewsets whose URLs are nested under an organization,
    e.g. /api/v1/organizations/<org_id>/projects/.

    Provides `get_organization()` used by the permission classes in
    apps.core.permissions, and a base queryset filtered to that organization.
    """

    organization_url_kwarg = "organization_pk"
    organization_field = "organization"

    def get_organization(self):
        from apps.organizations.models import Organization

        if not hasattr(self, "_organization"):
            org_id = self.kwargs.get(self.organization_url_kwarg)
            self._organization = get_object_or_404(Organization, id=org_id)
        return self._organization

    def get_queryset(self):
        queryset = super().get_queryset()
        return queryset.filter(**{self.organization_field: self.get_organization()})

    def perform_create(self, serializer):
        serializer.save(**{self.organization_field: self.get_organization()})


@extend_schema(responses={200: OpenApiTypes.OBJECT}, exclude=True)
@api_view(["GET"])
@permission_classes([AllowAny])
def health_check(request):
    """Simple liveness/readiness probe used by Docker/orchestrators."""
    return Response({"status": "ok"})

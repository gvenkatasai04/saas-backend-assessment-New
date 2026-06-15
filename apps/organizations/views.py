from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework import permissions, status, viewsets
from rest_framework.response import Response
from rest_framework.views import APIView
from drf_spectacular.utils import extend_schema

from apps.core.permissions import IsOrganizationAdmin, IsOrganizationMember
from apps.core.views import OrganizationScopedMixin

from .models import MembershipRole, Organization, OrganizationInvitation, OrganizationMembership
from .serializers import (
    AcceptInvitationSerializer,
    OrganizationInvitationSerializer,
    OrganizationMembershipSerializer,
    OrganizationSerializer,
    UpdateMembershipSerializer,
)


class OrganizationViewSet(viewsets.ModelViewSet):
    """
    Organizations the authenticated user belongs to.

    - list/retrieve: any member
    - create: any authenticated user (becomes owner)
    - update/destroy: owner/admin only
    """

    serializer_class = OrganizationSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return Organization.objects.filter(memberships__user=self.request.user, memberships__is_active=True)

    def get_permissions(self):
        if self.action in ("update", "partial_update", "destroy"):
            return [permissions.IsAuthenticated(), IsOrganizationAdmin()]
        return super().get_permissions()

    def get_organization(self):
        # Used by IsOrganizationAdmin for object-level checks on update/destroy
        return self.get_object()


class MembershipViewSet(OrganizationScopedMixin, viewsets.ModelViewSet):
    """Members of a given organization. Nested under /organizations/<organization_id>/members/."""

    serializer_class = OrganizationMembershipSerializer
    permission_classes = [permissions.IsAuthenticated, IsOrganizationMember]
    http_method_names = ["get", "patch", "delete", "head", "options"]
    queryset = OrganizationMembership.objects.select_related("user", "organization")

    def get_serializer_class(self):
        if self.action in ("partial_update", "update"):
            return UpdateMembershipSerializer
        return OrganizationMembershipSerializer

    def get_permissions(self):
        if self.action in ("partial_update", "update", "destroy"):
            return [permissions.IsAuthenticated(), IsOrganizationAdmin()]
        return super().get_permissions()

    def perform_destroy(self, instance):
        if instance.role == MembershipRole.OWNER:
            from rest_framework.exceptions import ValidationError

            raise ValidationError("The organization owner cannot be removed.")
        instance.delete()


class InvitationViewSet(OrganizationScopedMixin, viewsets.ModelViewSet):
    """Invitations for a given organization. Nested under /organizations/<organization_id>/invitations/."""

    serializer_class = OrganizationInvitationSerializer
    permission_classes = [permissions.IsAuthenticated, IsOrganizationAdmin]
    http_method_names = ["get", "post", "delete", "head", "options"]
    queryset = OrganizationInvitation.objects.select_related("invited_by", "organization")

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["organization"] = self.get_organization()
        return context

    def perform_create(self, serializer):
        serializer.save()

    def perform_destroy(self, instance):
        instance.status = OrganizationInvitation.Status.REVOKED
        instance.save(update_fields=["status"])


class AcceptInvitationView(APIView):
    """Authenticated user accepts a pending organization invitation by token."""

    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(request=AcceptInvitationSerializer, responses={200: OrganizationMembershipSerializer})
    @transaction.atomic
    def post(self, request):
        serializer = AcceptInvitationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        invitation = get_object_or_404(
            OrganizationInvitation,
            token=serializer.validated_data["token"],
            status=OrganizationInvitation.Status.PENDING,
        )

        if invitation.email.lower() != request.user.email.lower():
            return Response(
                {"detail": "This invitation was issued to a different email address."},
                status=status.HTTP_403_FORBIDDEN,
            )

        membership, _ = OrganizationMembership.objects.get_or_create(
            organization=invitation.organization,
            user=request.user,
            defaults={"role": invitation.role},
        )
        invitation.status = OrganizationInvitation.Status.ACCEPTED
        invitation.save(update_fields=["status"])

        return Response(OrganizationMembershipSerializer(membership).data, status=status.HTTP_200_OK)

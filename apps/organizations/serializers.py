from django.contrib.auth import get_user_model
from django.db import transaction
from rest_framework import serializers

from apps.accounts.serializers import UserSerializer
from .models import MembershipRole, Organization, OrganizationInvitation, OrganizationMembership

User = get_user_model()


class OrganizationSerializer(serializers.ModelSerializer):
    member_count = serializers.IntegerField(source="memberships.count", read_only=True)

    class Meta:
        model = Organization
        fields = ("id", "name", "slug", "owner", "member_count", "created_at", "updated_at")
        read_only_fields = ("id", "slug", "owner", "created_at", "updated_at")

    @transaction.atomic
    def create(self, validated_data):
        request = self.context["request"]
        organization = Organization.objects.create(owner=request.user, **validated_data)
        OrganizationMembership.objects.create(
            organization=organization, user=request.user, role=MembershipRole.OWNER
        )
        return organization


class OrganizationMembershipSerializer(serializers.ModelSerializer):
    user = UserSerializer(read_only=True)

    class Meta:
        model = OrganizationMembership
        fields = ("id", "user", "role", "is_active", "created_at")
        read_only_fields = ("id", "user", "created_at")


class UpdateMembershipSerializer(serializers.ModelSerializer):
    class Meta:
        model = OrganizationMembership
        fields = ("role", "is_active")

    def validate_role(self, value):
        if self.instance and self.instance.role == MembershipRole.OWNER and value != MembershipRole.OWNER:
            raise serializers.ValidationError("The organization owner's role cannot be changed.")
        return value


class OrganizationInvitationSerializer(serializers.ModelSerializer):
    invited_by = UserSerializer(read_only=True)

    class Meta:
        model = OrganizationInvitation
        fields = ("id", "email", "role", "invited_by", "status", "created_at")
        read_only_fields = ("id", "invited_by", "status", "created_at")

    def validate_email(self, value):
        organization = self.context["organization"]
        if OrganizationMembership.objects.filter(
            organization=organization, user__email__iexact=value
        ).exists():
            raise serializers.ValidationError("This user is already a member of the organization.")
        if OrganizationInvitation.objects.filter(
            organization=organization, email__iexact=value, status=OrganizationInvitation.Status.PENDING
        ).exists():
            raise serializers.ValidationError("An invitation is already pending for this email.")
        return value

    def create(self, validated_data):
        organization = self.context["organization"]
        request = self.context["request"]
        return OrganizationInvitation.objects.create(
            organization=organization, invited_by=request.user, **validated_data
        )


class AcceptInvitationSerializer(serializers.Serializer):
    token = serializers.CharField()

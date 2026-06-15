import pytest
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from apps.core.factories import OrganizationFactory, UserFactory
from apps.organizations.models import MembershipRole, OrganizationInvitation, OrganizationMembership

pytestmark = pytest.mark.django_db


@pytest.fixture
def client():
    return APIClient()


def test_create_organization_makes_creator_owner(client):
    user = UserFactory()
    client.force_authenticate(user=user)

    response = client.post(reverse("organizations:organization-list"), {"name": "Acme Inc"}, format="json")

    assert response.status_code == status.HTTP_201_CREATED
    org_id = response.data["id"]
    membership = OrganizationMembership.objects.get(organization_id=org_id, user=user)
    assert membership.role == MembershipRole.OWNER
    assert response.data["slug"] == "acme-inc"


def test_user_only_sees_their_organizations(client):
    user = UserFactory()
    other_user = UserFactory()
    OrganizationFactory(owner=user)
    OrganizationFactory(owner=other_user)

    client.force_authenticate(user=user)
    response = client.get(reverse("organizations:organization-list"))

    assert response.status_code == status.HTTP_200_OK
    assert response.data["count"] == 1


def test_non_member_cannot_view_organization(client):
    org = OrganizationFactory()
    outsider = UserFactory()
    client.force_authenticate(user=outsider)

    response = client.get(reverse("organizations:organization-detail", args=[org.id]))

    assert response.status_code == status.HTTP_404_NOT_FOUND


def test_member_cannot_update_organization(client):
    org = OrganizationFactory()
    member = UserFactory()
    OrganizationMembership.objects.create(organization=org, user=member, role=MembershipRole.MEMBER)
    client.force_authenticate(user=member)

    response = client.patch(reverse("organizations:organization-detail", args=[org.id]), {"name": "New Name"}, format="json")

    assert response.status_code == status.HTTP_403_FORBIDDEN


def test_admin_can_update_organization(client):
    org = OrganizationFactory()
    admin = UserFactory()
    OrganizationMembership.objects.create(organization=org, user=admin, role=MembershipRole.ADMIN)
    client.force_authenticate(user=admin)

    response = client.patch(reverse("organizations:organization-detail", args=[org.id]), {"name": "New Name"}, format="json")

    assert response.status_code == status.HTTP_200_OK
    org.refresh_from_db()
    assert org.name == "New Name"


def test_invite_member_and_accept(client):
    org = OrganizationFactory()
    invitee = UserFactory(email="invitee@example.com")

    client.force_authenticate(user=org.owner)
    response = client.post(
        reverse("organizations:organization-invitations-list", args=[org.id]),
        {"email": "invitee@example.com", "role": "member"},
        format="json",
    )
    assert response.status_code == status.HTTP_201_CREATED
    invitation = OrganizationInvitation.objects.get(email="invitee@example.com")

    client.force_authenticate(user=invitee)
    accept_response = client.post(
        reverse("organizations:accept-invitation"), {"token": invitation.token}, format="json"
    )

    assert accept_response.status_code == status.HTTP_200_OK
    assert OrganizationMembership.objects.filter(organization=org, user=invitee).exists()
    invitation.refresh_from_db()
    assert invitation.status == OrganizationInvitation.Status.ACCEPTED


def test_member_cannot_invite(client):
    org = OrganizationFactory()
    member = UserFactory()
    OrganizationMembership.objects.create(organization=org, user=member, role=MembershipRole.MEMBER)
    client.force_authenticate(user=member)

    response = client.post(
        reverse("organizations:organization-invitations-list", args=[org.id]),
        {"email": "someone@example.com", "role": "member"},
        format="json",
    )

    assert response.status_code == status.HTTP_403_FORBIDDEN


def test_owner_cannot_be_removed(client):
    org = OrganizationFactory()
    client.force_authenticate(user=org.owner)
    membership = OrganizationMembership.objects.get(organization=org, user=org.owner)

    response = client.delete(
        reverse("organizations:organization-members-detail", args=[org.id, membership.id])
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert OrganizationMembership.objects.filter(id=membership.id).exists()

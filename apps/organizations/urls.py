from django.urls import path
from rest_framework_nested import routers

from . import views

app_name = "organizations"

router = routers.SimpleRouter()
router.register("organizations", views.OrganizationViewSet, basename="organization")

organizations_router = routers.NestedSimpleRouter(router, "organizations", lookup="organization")
organizations_router.register("members", views.MembershipViewSet, basename="organization-members")
organizations_router.register("invitations", views.InvitationViewSet, basename="organization-invitations")

urlpatterns = (
    [path("invitations/accept/", views.AcceptInvitationView.as_view(), name="accept-invitation")]
    + router.urls
    + organizations_router.urls
)

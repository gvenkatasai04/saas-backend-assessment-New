import factory
from django.contrib.auth import get_user_model

from apps.organizations.models import MembershipRole, Organization, OrganizationMembership
from apps.subscriptions.models import Plan, Subscription, SubscriptionStatus

User = get_user_model()


class UserFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = User
        django_get_or_create = ("email",)

    email = factory.Sequence(lambda n: f"user{n}@example.com")
    first_name = "Test"
    last_name = "User"

    @factory.post_generation
    def password(self, create, extracted, **kwargs):
        self.set_password(extracted or "TestPass123!")
        if create:
            self.save()


class OrganizationFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Organization

    name = factory.Sequence(lambda n: f"Organization {n}")
    owner = factory.SubFactory(UserFactory)

    @factory.post_generation
    def with_owner_membership(self, create, extracted, **kwargs):
        if create:
            OrganizationMembership.objects.get_or_create(
                organization=self, user=self.owner, defaults={"role": MembershipRole.OWNER}
            )


class PlanFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Plan
        django_get_or_create = ("slug",)

    name = factory.Sequence(lambda n: f"Plan {n}")
    slug = factory.Sequence(lambda n: f"plan-{n}")
    price_cents = 2900
    features = ["advanced_reports"]
    usage_limits = {"api_calls": 100, "advanced_reports": 5}


class SubscriptionFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Subscription

    organization = factory.SubFactory(OrganizationFactory)
    plan = factory.SubFactory(PlanFactory)
    status = SubscriptionStatus.ACTIVE

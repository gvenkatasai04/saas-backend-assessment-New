from django.core.management.base import BaseCommand

from apps.subscriptions.models import Plan


class Command(BaseCommand):
    help = "Seed default subscription plans (Free, Starter, Pro)."

    def handle(self, *args, **options):
        plans = [
            {
                "name": "Free",
                "slug": "free",
                "description": "Basic access for small teams getting started.",
                "price_cents": 0,
                "interval": Plan.Interval.MONTHLY,
                "features": ["api_access"],
                "usage_limits": {"api_calls": 1000, "seats": 3, "projects": 1},
            },
            {
                "name": "Starter",
                "slug": "starter",
                "description": "For growing teams that need more capacity.",
                "price_cents": 2900,
                "interval": Plan.Interval.MONTHLY,
                "features": ["api_access", "advanced_reports"],
                "usage_limits": {"api_calls": 10000, "seats": 10, "projects": 10, "advanced_reports": 50},
            },
            {
                "name": "Pro",
                "slug": "pro",
                "description": "For organizations that need unlimited scale and priority support.",
                "price_cents": 9900,
                "interval": Plan.Interval.MONTHLY,
                "features": ["api_access", "advanced_reports", "priority_support"],
                "usage_limits": {"seats": 50, "projects": 100},
            },
        ]

        for plan_data in plans:
            plan, created = Plan.objects.update_or_create(
                slug=plan_data["slug"], defaults=plan_data
            )
            status = "Created" if created else "Updated"
            self.stdout.write(self.style.SUCCESS(f"{status} plan: {plan.name}"))

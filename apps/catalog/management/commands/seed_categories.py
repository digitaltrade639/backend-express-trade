from django.core.management.base import BaseCommand

from apps.catalog.models import Category

# From the concept deck's homepage. Subcategories are added later via admin.
DEFAULT_CATEGORIES = [
    "Lighting",
    "Decorative Lighting",
    "Ceiling Fans",
    "Home Automation",
    "Switchgears",
    "Electrical Products",
]


class Command(BaseCommand):
    help = "Create the starter product categories (idempotent)."

    def handle(self, *args, **options):
        for order, name in enumerate(DEFAULT_CATEGORIES):
            _, created = Category.objects.get_or_create(
                name=name, parent=None, defaults={"order": order}
            )
            self.stdout.write(f"{'created' if created else 'exists '}: {name}")

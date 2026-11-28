import django_filters
from django.db.models import Q

from .models import Product


class ProductFilter(django_filters.FilterSet):
    category = django_filters.CharFilter(method="filter_category", help_text="Category or subcategory slug")
    vertical = django_filters.ChoiceFilter(choices=Product.Vertical.choices)
    featured = django_filters.BooleanFilter(field_name="is_featured")
    search = django_filters.CharFilter(method="filter_search")

    class Meta:
        model = Product
        fields = ["category", "vertical", "featured", "search"]

    def filter_category(self, qs, name, value):
        # A parent category includes products of all its subcategories.
        return qs.filter(Q(category__slug=value) | Q(category__parent__slug=value))

    def filter_search(self, qs, name, value):
        return qs.filter(
            Q(name__icontains=value)
            | Q(short_description__icontains=value)
            | Q(category__name__icontains=value)
        )

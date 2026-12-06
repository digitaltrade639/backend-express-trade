import django_filters
from django.db.models import Q

from .models import Product


class ProductFilter(django_filters.FilterSet):
    category = django_filters.CharFilter(method="filter_category", help_text="Category or subcategory slug")
    brand = django_filters.CharFilter(field_name="brand__slug", help_text="Brand slug")
    # `vertical` is the older way to ask the same question and keeps working: main / ambiance.
    vertical = django_filters.ChoiceFilter(choices=Product.Vertical.choices, method="filter_vertical")
    is_ambiance = django_filters.BooleanFilter(field_name="is_ambiance", help_text="true = Ambiance products only")
    featured = django_filters.BooleanFilter(field_name="is_featured")
    search = django_filters.CharFilter(method="filter_search")

    class Meta:
        model = Product
        fields = ["category", "brand", "vertical", "is_ambiance", "featured", "search"]

    def filter_vertical(self, qs, name, value):
        return qs.filter(is_ambiance=value == Product.Vertical.AMBIANCE)

    def filter_category(self, qs, name, value):
        return qs.filter(Q(category__slug=value) | Q(sub_category__slug=value))

    def filter_search(self, qs, name, value):
        return qs.filter(
            Q(name__icontains=value)
            | Q(short_description__icontains=value)
            | Q(category__name__icontains=value)
            | Q(sub_category__name__icontains=value)
            | Q(brand__name__icontains=value)
            | Q(documents__title__icontains=value)  # the document's title (e.g. "LED Panel Datasheet")
            | Q(documents__key_points__icontains=value)  # key points picked from the product's PDFs
        ).distinct()

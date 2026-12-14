import django_filters
from django.db.models import Q

from .models import Brand, Category, Product


class ProductFilter(django_filters.FilterSet):
    """Combine freely; every parameter must match:
    /products/?category=fans&subcategory=ceiling-fans&brand=usha,bajaj"""

    category = django_filters.CharFilter(method="filter_category", help_text="Category or subcategory slug")
    subcategory = django_filters.CharFilter(method="filter_subcategory", help_text="Subcategory slug")
    brand = django_filters.CharFilter(
        method="filter_brand", help_text="Brand slug, or several separated by commas (e.g. usha,bajaj)")
    # `vertical` is the older way to ask the same question and keeps working: main / ambiance.
    vertical = django_filters.ChoiceFilter(choices=Product.Vertical.choices, method="filter_vertical")
    is_ambiance = django_filters.BooleanFilter(field_name="is_ambiance", help_text="true = Ambiance products only")
    featured = django_filters.BooleanFilter(field_name="is_featured")
    search = django_filters.CharFilter(method="filter_search")

    class Meta:
        model = Product
        fields = ["category", "subcategory", "brand", "vertical", "is_ambiance", "featured", "search"]

    def filter_vertical(self, qs, name, value):
        return qs.filter(is_ambiance=value == Product.Vertical.AMBIANCE)

    def filter_category(self, qs, name, value):
        return qs.filter(Q(category__slug=value) | Q(sub_category__slug=value))

    def filter_subcategory(self, qs, name, value):
        return qs.filter(sub_category__slug=value, sub_category__is_active=True)

    def filter_brand(self, qs, name, value):
        slugs = [s.strip() for s in value.split(",") if s.strip()]
        return qs.filter(brand__slug__in=slugs) if slugs else qs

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


def _live_products(prefix=""):
    """Conditions for products the public can see (as on /products/): active, in an active category."""
    return Q(**{f"{prefix}is_active": True, f"{prefix}category__is_active": True})


class BrandFilter(django_filters.FilterSet):
    """Brands taken from the live products in a category and/or subcategory.

    ?category=fans                          brands with products in Fans (or any of its subcategories)
    ?subcategory=ceiling-fans               brands with products in that subcategory
    ?category=fans&subcategory=ceiling-fans both, on the same product (empty if the subcategory is not in Fans)
    """

    category = django_filters.CharFilter(
        method="filter_products",
        help_text="Category slug: brands with products in this category (or any of its subcategories). "
                  "A subcategory slug also works.")
    subcategory = django_filters.CharFilter(
        method="filter_products", help_text="Subcategory slug: brands with products in this subcategory")

    class Meta:
        model = Brand
        fields = ["category", "subcategory"]

    def filter_products(self, qs, name, value):
        return qs  # applied once, for both parameters together, in filter_queryset

    def filter_queryset(self, queryset):
        queryset = super().filter_queryset(queryset)
        category = self.form.cleaned_data.get("category")
        subcategory = self.form.cleaned_data.get("subcategory")
        if not (category or subcategory):
            return queryset
        # One filter() call, so every condition applies to the same product.
        products = _live_products("products__")
        if category:
            products &= Q(products__category__slug=category) | Q(products__sub_category__slug=category)
        if subcategory:
            products &= Q(products__sub_category__slug=subcategory, products__sub_category__is_active=True)
        return queryset.filter(products).distinct()


class SubcategoryFilter(django_filters.FilterSet):
    category = django_filters.CharFilter(field_name="parent__slug", help_text="Parent category slug")

    class Meta:
        model = Category
        fields = ["category"]

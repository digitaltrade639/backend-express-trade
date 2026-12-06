from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import viewsets
from rest_framework.filters import OrderingFilter

from apps.common.api import PublicAPIMixin

from .filters import ProductFilter
from .models import Brand, Category, Product
from .serializers import (
    BrandSerializer,
    CategorySerializer,
    ProductDetailSerializer,
    ProductListSerializer,
)


class CategoryViewSet(PublicAPIMixin, viewsets.ReadOnlyModelViewSet):
    """Top-level categories with their subcategories nested."""

    resource_name, resource_name_plural = "Category", "Categories"
    serializer_class = CategorySerializer
    lookup_field = "slug"
    pagination_class = None

    def get_queryset(self):
        return Category.objects.filter(is_active=True, parent__isnull=True).prefetch_related("children")


class BrandViewSet(PublicAPIMixin, viewsets.ReadOnlyModelViewSet):
    """Active brands, A to Z. Use a brand's slug as ?brand= on /products/ to list its products."""

    resource_name, resource_name_plural = "Brand", "Brands"
    queryset = Brand.objects.filter(is_active=True)
    serializer_class = BrandSerializer
    lookup_field = "slug"
    pagination_class = None


class ProductViewSet(PublicAPIMixin, viewsets.ReadOnlyModelViewSet):
    resource_name, resource_name_plural = "Product", "Products"
    lookup_field = "slug"
    filterset_class = ProductFilter
    filter_backends = [DjangoFilterBackend, OrderingFilter]
    ordering_fields = ["name", "published_at"]

    def get_queryset(self):
        qs = Product.objects.filter(is_published=True, category__is_active=True).select_related("category", "sub_category", "brand")
        if self.action == "retrieve":
            return qs.prefetch_related("images", "specs", "variants", "documents")
        return qs.prefetch_related("images", "documents")

    def get_serializer_class(self):
        return ProductDetailSerializer if self.action == "retrieve" else ProductListSerializer

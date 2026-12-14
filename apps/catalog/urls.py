from django.urls import path
from rest_framework.routers import DefaultRouter

from .import_api import BrandImportView, ProductImportView
from .views import BrandViewSet, CategoryViewSet, ProductViewSet, SubcategoryViewSet

router = DefaultRouter()
router.register("categories", CategoryViewSet, basename="category")
router.register("subcategories", SubcategoryViewSet, basename="subcategory")
router.register("brands", BrandViewSet, basename="brand")
router.register("products", ProductViewSet, basename="product")

urlpatterns = [
    path("import/products/", ProductImportView.as_view(), name="product-import"),
    path("import/brands/", BrandImportView.as_view(), name="brand-import"),
] + router.urls

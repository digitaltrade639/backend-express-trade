from django.urls import path
from rest_framework.routers import DefaultRouter

from .views import BannerViewSet, PageViewSet, TestimonialViewSet, site_settings

router = DefaultRouter()
router.register("banners", BannerViewSet, basename="banner")
router.register("testimonials", TestimonialViewSet, basename="testimonial")
router.register("pages", PageViewSet, basename="page")

urlpatterns = [path("site-settings/", site_settings), *router.urls]

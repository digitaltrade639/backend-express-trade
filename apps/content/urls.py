from django.urls import path
from rest_framework.routers import DefaultRouter

from .views import BannerViewSet, PageViewSet, SiteSettingView, TestimonialViewSet

router = DefaultRouter()
router.register("banners", BannerViewSet, basename="banner")
router.register("testimonials", TestimonialViewSet, basename="testimonial")
router.register("pages", PageViewSet, basename="page")

urlpatterns = [path("site-settings/", SiteSettingView.as_view()), *router.urls]
